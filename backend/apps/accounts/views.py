from apps.accounts.permissions import IsDirectorOrAdmin
from rest_framework import views, viewsets, permissions, status
from rest_framework.response import Response
from rest_framework.authtoken.models import Token
from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from apps.audit.recorder import log_event
from .models import User, DynamicRole
from .security import client_ip, login_locked, record_login_failure, clear_login_failures, reset_allowed, lock_message, \
    change_pw_locked, record_change_pw_failure, clear_change_pw_failures
from .serializers import UserSerializer, DynamicRoleSerializer

def _tell_lock(user, what):
    """Owner, 21 Dec 2026 ("fix all gap"): a paused login is reported to the Admin (who has the Audit Log)
    and the Director; the Admin's own is reported to the Admin only (Admin matters stay private)."""
    try:
        from apps.notifications.services import notify
        roles = ['admin'] if user.role == 'admin' else ['admin', 'director']
        people = list(User.objects.filter(role__in=roles, is_active=True, is_active_employee=True))
        for who in people:
            hint = 'If it was not them, check the Audit Log.' if who.role == 'admin' else 'If it was not them, tell the Admin.'
            notify([who], 'Login paused after wrong passwords', f'{user.get_full_name() or user.email} ({user.email}) {what} {hint}',
                   'SECURITY', '/audit' if who.role == 'admin' else '/', 'WARNING', include_actor=True)
    except Exception:
        pass


class LoginView(views.APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        email = request.data.get('email', '').strip().lower()
        password = request.data.get('password', '')

        if not email or not password:
            return Response(
                {'detail': 'Email and password are required.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Security fix 5 Dec 2026: lock after repeated wrong passwords; one general message so the
        # login page never tells a stranger whether an email belongs to someone here.
        ip = client_ip(request)
        def locked_reply(left):
            # Owner, 21 Dec 2026: 10-minute lock, and the sign-in page counts down the time left.
            return Response({'detail': lock_message(left), 'code': 'login_locked', 'retry_after': left},
                            status=status.HTTP_429_TOO_MANY_REQUESTS, headers={'Retry-After': str(left)})
        left = login_locked(email, ip)
        if left:
            log_event('Login blocked (locked)', 'Accounts', details=f'Email: {email}', request=request)
            return locked_reply(left)
        failed = Response({'detail': 'Invalid email or password. If you have not set your password yet, use the link '
                                     'in your welcome email or ask the Director to resend it.'},
                          status=status.HTTP_401_UNAUTHORIZED)

        user = User.objects.filter(email__iexact=email).first()
        if user is None:
            User().set_password(password)   # same time as a real check, so the answer gives nothing away
            record_login_failure(email, ip)
            log_event('Login failed', 'Accounts', details=f'Unknown email: {email}', request=request)
            left = login_locked(email, ip)
            return locked_reply(left) if left else failed

        if not user.has_usable_password() or not user.check_password(password):
            just_locked = record_login_failure(email, ip)
            log_event('Login failed', 'Accounts', user.pk, user.email,
                      details='Password not set yet' if not user.has_usable_password() else 'Wrong password', request=request)
            if just_locked:
                log_event('Login locked for 10 minutes', 'Accounts', user.pk, user.email,
                          details='5 wrong passwords in a row', request=request)
                _tell_lock(user, 'had 5 wrong passwords in a row, so that login is paused for 10 minutes.')
            left = login_locked(email, ip)
            return locked_reply(left) if left else failed
        clear_login_failures(email)

        if not user.is_active or not user.is_active_employee:
            return Response(
                {'detail': 'This account has been deactivated. Please contact AgenticX administration.'},
                status=status.HTTP_403_FORBIDDEN
            )

        token, _ = Token.objects.get_or_create(user=user)
        from .authentication import token_expired
        if token_expired(token):  # unused for too long: start a fresh login
            token.delete()
            token = Token.objects.create(user=user)
        log_event('Logged in', 'Accounts', user.pk, user.email, actor=user, request=request)
        user_data = UserSerializer(user).data

        return Response({
            'token': token.key,
            'user': user_data,
        })

class LogoutView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        log_event('Logged out', 'Accounts', request.user.pk, request.user.email, actor=request.user, request=request)
        try:
            request.user.auth_token.delete()
        except Exception:
            pass
        return Response({'detail': 'Successfully logged out.'})

class MeView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        return Response(UserSerializer(request.user).data)

class DynamicRoleViewSet(viewsets.ModelViewSet):
    """Role templates. Logic-gap fix (2 Dec 2026): only the Director/Admin can see them and only the
    Director can change them (before, any logged-in user could)."""
    queryset = DynamicRole.objects.all().order_by('name')
    serializer_class = DynamicRoleSerializer
    permission_classes = [IsDirectorOrAdmin]

    def check_permissions(self, request):
        super().check_permissions(request)
        if request.method not in permissions.SAFE_METHODS and not (request.user.is_superuser or request.user.role == 'director'):
            self.permission_denied(request, message='Only the Director can change roles.')


class UserViewSet(viewsets.ReadOnlyModelViewSet):
    """Logins. Director/Admin see everyone; others only themselves (logic-gap fix 2 Dec 2026)."""
    serializer_class = UserSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        qs = User.objects.all().order_by('first_name', 'last_name')
        u = self.request.user
        return qs if (u.is_superuser or u.role in ('director', 'admin')) else qs.filter(pk=u.pk)


def _password_errors(password, user):
    try:
        validate_password(password, user)
    except DjangoValidationError as e:
        return ' '.join(e.messages)
    return None


class SetPasswordView(views.APIView):
    """First-time password (or a resent link): the link from the welcome email carries uid + token."""
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def post(self, request):
        uid = request.data.get('uid', '')
        token = request.data.get('token', '')
        password = request.data.get('password', '')
        try:
            user = User.objects.get(pk=force_str(urlsafe_base64_decode(uid)))
        except Exception:
            user = None
        if user is None or not default_token_generator.check_token(user, token):
            return Response({'detail': 'This link is invalid, already used or has expired. Use "Forgot password?" on the login page to get a new one.'},
                            status=status.HTTP_400_BAD_REQUEST)
        if not user.is_active or not user.is_active_employee:
            return Response({'detail': 'This account has been deactivated. Please contact AgenticX administration.'},
                            status=status.HTTP_403_FORBIDDEN)
        err = _password_errors(password, user)
        if err:
            return Response({'detail': err}, status=status.HTTP_400_BAD_REQUEST)
        user.set_password(password)  # also makes the link unusable (token depends on the password)
        user.save()
        clear_login_failures(user.email)   # a new password ends a sign-in pause at once (21 Dec 2026)
        clear_change_pw_failures(user)
        log_event('Password set (from link)', 'Accounts', user.pk, user.email, actor=user, request=request)
        Token.objects.filter(user=user).delete()
        return Response({'detail': 'Password set. You can now log in.', 'email': user.email})


FORGOT_REPLY = ('If this email belongs to an active WorkHub login, a link to set a new password has been sent to it. '
                'Check your inbox (and spam folder). The link works once.')


class ForgotPasswordView(views.APIView):
    """'Forgot password?' on the login page (owner, 9 Dec 2026): emails a one-time set-password link.
    Always gives the same answer, so nobody can find out which emails have a login. Limited to
    3 requests per email and 10 per network address per hour."""
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def post(self, request):
        email = (request.data.get('email') or '').strip().lower()
        if not email or '@' not in email:
            return Response({'detail': 'Please enter your login email.'}, status=status.HTTP_400_BAD_REQUEST)
        if not reset_allowed(email, client_ip(request)):
            return Response({'detail': FORGOT_REPLY})
        user = User.objects.filter(email__iexact=email, is_active=True, is_active_employee=True).first()
        emp = getattr(user, 'employee', None) if user else None
        if user and emp and emp.employment_status == 'ACTIVE':
            from .emails import send_login_invite
            try:
                send_login_invite(user, emp, 'reset')
                log_event('Password reset requested', 'Accounts', user.pk, user.email, actor=user, request=request)
            except Exception as exc:  # same reply for the person; the failure goes to the error log
                import logging
                logging.getLogger('django').error('Forgot-password email to %s failed: %s', email, exc)
        return Response({'detail': FORGOT_REPLY})


class ChangePasswordView(views.APIView):
    """Logged-in user changes their own password (needs the current one)."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        user = request.user
        current = request.data.get('current_password', '')
        new = request.data.get('new_password', '')
        # Owner, 21 Dec 2026: 5 wrong current passwords -> 10 minutes' pause, with the time left shown.
        left = change_pw_locked(user)
        if left:
            return Response({'detail': lock_message(left), 'code': 'login_locked', 'retry_after': left},
                            status=status.HTTP_429_TOO_MANY_REQUESTS, headers={'Retry-After': str(left)})
        if not user.check_password(current):
            log_event('Change password: wrong current password', 'Accounts', user.pk, user.email, actor=user, request=request)
            if record_change_pw_failure(user):
                _tell_lock(user, 'typed a wrong current password 5 times in "Change password", so it is paused for 10 minutes.')
                left = change_pw_locked(user)
                return Response({'detail': lock_message(left), 'code': 'login_locked', 'retry_after': left},
                                status=status.HTTP_429_TOO_MANY_REQUESTS, headers={'Retry-After': str(left)})
            return Response({'detail': 'Your current password is not correct.'}, status=status.HTTP_400_BAD_REQUEST)
        clear_change_pw_failures(user)
        if current == new:
            return Response({'detail': 'The new password must be different from the current one.'}, status=status.HTTP_400_BAD_REQUEST)
        err = _password_errors(new, user)
        if err:
            return Response({'detail': err}, status=status.HTTP_400_BAD_REQUEST)
        user.set_password(new)
        user.save()
        log_event('Password changed', 'Accounts', user.pk, user.email, actor=user, request=request)
        # Log out other devices: issue a fresh token for this session only.
        Token.objects.filter(user=user).delete()
        token = Token.objects.create(user=user)
        return Response({'detail': 'Password changed.', 'token': token.key})
