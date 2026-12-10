"""Emergency login link (owner, 9 Dec 2026).

For when nobody can fix a login from inside WorkHub, e.g. the Admin forgot their password and
email is not working. Needs access to the server itself, so it is safe to keep.

    python manage.py emergency_login_link admin@agenticx.co.in
    python manage.py emergency_login_link admin@agenticx.co.in --activate   # also re-enable a blocked login

Prints a one-time set-password link (valid PASSWORD_RESET_TIMEOUT, normally 3 days). Pass it to that
person only. The current password keeps working until the link is used. Every use is written to the
Audit Log.
"""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.accounts.emails import set_password_link
from apps.accounts.models import User
from apps.audit.recorder import log_event


class Command(BaseCommand):
    help = 'Print a one-time set-password link for a login (emergency use, server only).'

    def add_arguments(self, parser):
        parser.add_argument('email')
        parser.add_argument('--activate', action='store_true',
                            help='Also make the login and employee record Active again if they were blocked.')

    def handle(self, email, activate=False, **opts):
        user = User.objects.filter(email__iexact=email.strip()).first()
        if user is None:
            raise CommandError(f'No login with the email {email}.')
        emp = getattr(user, 'employee', None)
        blocked = not (user.is_active and user.is_active_employee) or (emp and emp.employment_status != 'ACTIVE')
        if blocked and not activate:
            raise CommandError('This login is blocked (not Active). Run again with --activate to re-enable it.')
        if blocked and activate:
            user.is_active = user.is_active_employee = True
            user.save(update_fields=['is_active', 'is_active_employee'])
            if emp and emp.employment_status != 'ACTIVE':
                emp.employment_status = 'ACTIVE'
                emp.last_working_day = None
                emp.save(update_fields=['employment_status', 'last_working_day'])
        link = set_password_link(user)
        log_event('Emergency login link made (server command)', 'Accounts', user.pk, user.email,
                  details='Re-activated as well.' if blocked else '')
        days = settings.PASSWORD_RESET_TIMEOUT // 86400
        name = emp.full_name if emp else user.email
        self.stdout.write(self.style.SUCCESS(f'Set-password link for {name} ({user.get_role_display()}):'))
        self.stdout.write(link)
        self.stdout.write(f'It works once and expires in {days} days. Send it only to this person.')
