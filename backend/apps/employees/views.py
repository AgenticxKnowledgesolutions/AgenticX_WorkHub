import re

from django.db import models, transaction
from django.utils import timezone
from rest_framework import viewsets, permissions, filters
from rest_framework.authtoken.models import Token
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from django.conf import settings

from apps.accounts.emails import real_email_on, send_login_invite, send_profile_updated, set_password_link
from apps.accounts.models import User
from .models import CustomRole, Department, Designation, Employee
from .serializers import CustomRoleSerializer, DepartmentSerializer, DesignationSerializer, EmployeeSerializer

# Employee access rules (owner decision, 21 Nov 2026):
# - Director: adds and edits employees (incl. role, status), resends login emails.
#   9 Dec 2026 (owner): the Admin adds the Director (the Director gets the login email), and the
#   Director then adds everyone else. The Director can't add, edit or send login links to Admins.
# - Admin: sees every employee's full details; adds/edits employees of every role (17 Dec 2026).
# - Everyone else: basic directory (name, ID, email, department, designation); full details only for themselves.
# - Employees are never deleted: set status Inactive/Resigned, which blocks their login at once.
# - Every add/edit emails the employee (welcome + set-password link, or "details updated").

EMP_ID_PREFIX = 'AKSKL'
EMP_ID_FIRST = 2001  # AKSKL02001 (owner decision F4)

FIELD_LABELS = {
    'full_name': 'Name', 'email': 'Login email', 'phone': 'Phone', 'date_of_joining': 'Joining date',
    'department': 'Department', 'designation': 'Designation', 'reporting_manager': 'Reporting manager',
    'employment_status': 'Status', 'last_working_day': 'Last working day', 'skills': 'Skills', 'emergency_contact_name': 'Emergency contact name', 'emergency_contact_phone': 'Emergency contact number', 'blood_group': 'Blood group',
    'bio': 'Bio', 'employee_id': 'Employee ID', 'role': 'Role',
}


def is_director(user):
    return user.is_superuser or getattr(user, 'role', None) == 'director'


def next_employee_id():
    nums = []
    for code in Employee.objects.filter(employee_id__istartswith=EMP_ID_PREFIX).values_list('employee_id', flat=True):
        tail = code[len(EMP_ID_PREFIX):]
        if tail.isdigit():
            nums.append(int(tail))
    n = max(nums) + 1 if nums else EMP_ID_FIRST
    code = f'{EMP_ID_PREFIX}{n:05d}'
    while Employee.objects.filter(employee_id__iexact=code).exists():
        n += 1
        code = f'{EMP_ID_PREFIX}{n:05d}'
    return code


def leave_balances_for(employee):
    from apps.leave.models import LeaveType, LeaveBalance
    year = timezone.localdate().year
    for lt in LeaveType.objects.filter(is_active=True):
        LeaveBalance.objects.get_or_create(
            employee=employee, leave_type=lt, year=year,
            defaults={'allocated_days': lt.max_days_per_year, 'used_days': 0},
        )


def split_name(full_name):
    parts = full_name.split(' ', 1)
    return parts[0][:150], (parts[1] if len(parts) > 1 else '')[:150]


def is_admin(user):
    return getattr(user, 'role', None) == 'admin' and not user.is_superuser


def can_manage(user, role):
    """May this user add/edit an employee with this login role?
    Admin -> every role except Admin (owner, 17 Dec 2026: only one Admin); Director -> everyone except Admins."""
    if user.is_superuser:
        return True
    if is_admin(user):
        return role != 'admin'
    if getattr(user, 'role', None) == 'director':
        return role != 'admin'
    return False


class DirectorWrite(permissions.BasePermission):
    """Any logged-in user may read; only the Director (and the Admin, for Directors) may change."""
    message = 'Only the Director can add or change employee records.'

    def has_permission(self, request, view):
        if not (request.user and request.user.is_authenticated):
            return False
        return request.method in permissions.SAFE_METHODS or is_director(request.user) or is_admin(request.user)


class LeadWrite(DirectorWrite):
    message = 'Only the Director or the Admin can add departments and designations.'


class _DeleteIfUnused:
    """Owner, 21 Dec 2026: added roles, departments and designations can be edited and deleted.
    Delete only when no employee (current or former) has it; otherwise hide it from the list instead."""
    what = 'item'

    def perform_destroy(self, instance):
        used = Employee.objects.filter(**{self.used_by: instance})
        if used.exists():
            n = used.count()
            names = ', '.join(used.order_by('full_name').values_list('full_name', flat=True)[:5])
            raise ValidationError({'detail': f'{n} {"person has" if n == 1 else "people have"} this {self.what} '
                                             f'({names}{", ..." if n > 5 else ""}). Change them to another {self.what} first, '
                                             'or use "Hide from list" to keep their history.'})
        instance.delete()


class DepartmentViewSet(_DeleteIfUnused, viewsets.ModelViewSet):
    queryset = Department.objects.all().order_by('name')
    serializer_class = DepartmentSerializer
    permission_classes = [LeadWrite]
    http_method_names = ['get', 'post', 'put', 'patch', 'delete', 'head', 'options']
    what, used_by = 'department', 'department'


class DesignationViewSet(_DeleteIfUnused, viewsets.ModelViewSet):
    queryset = Designation.objects.all().order_by('title')
    serializer_class = DesignationSerializer
    permission_classes = [LeadWrite]
    http_method_names = ['get', 'post', 'put', 'patch', 'delete', 'head', 'options']
    what, used_by = 'designation', 'designation'


class CustomRoleViewSet(_DeleteIfUnused, viewsets.ModelViewSet):
    """Roles added by the Director/Admin (owner, 18 Dec 2026, option A). Each works like a built-in role.
    Deleted only when nobody has it (owner, 21 Dec 2026); changing "works like" updates everyone who has the role."""
    queryset = CustomRole.objects.all().order_by('name')
    serializer_class = CustomRoleSerializer
    permission_classes = [LeadWrite]
    http_method_names = ['get', 'post', 'put', 'patch', 'delete', 'head', 'options']
    what, used_by = 'role', 'custom_role'

    def perform_update(self, serializer):
        role = serializer.save()
        # One by one (not a bulk update) so each person's access change lands in the Audit Log.
        for u in User.objects.filter(employee__custom_role=role).exclude(role=role.base_role):
            u.role = role.base_role
            u.save(update_fields=['role'])


class EmployeeViewSet(viewsets.ModelViewSet):
    serializer_class = EmployeeSerializer
    permission_classes = [DirectorWrite]
    http_method_names = ['get', 'post', 'put', 'patch', 'delete', 'head', 'options']  # delete: owner, 17 Dec 2026
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['full_name', 'employee_id', 'email']
    ordering_fields = ['full_name', 'employee_id', 'date_of_joining', 'created_at']

    def get_queryset(self):
        qs = Employee.objects.select_related('department', 'designation', 'reporting_manager', 'user').all()
        status_filter = self.request.query_params.get('status')
        dept_filter = self.request.query_params.get('department')
        if status_filter:
            qs = qs.filter(employment_status=status_filter)
        if dept_filter:
            qs = qs.filter(department_id=dept_filter)
        return qs.order_by('full_name')

    @action(detail=False, methods=['get'], url_path='next-id')
    def next_id(self, request):
        return Response({'employee_id': next_employee_id()})

    # ---------- add ----------
    def _check_target(self, role, adding=False):
        user = self.request.user
        if adding and role == 'intern':
            # Owner, 9 Dec 2026: the Intern role is no longer used for new employees.
            raise ValidationError({'role': 'The Intern role is no longer used. Please choose another role.'})
        if can_manage(user, role):
            return
        if is_admin(user):
            raise PermissionDenied('There is only one Admin. The Admin role cannot be given to anyone else.')
        raise PermissionDenied('Only the Admin can add or change an Admin account.')

    def perform_create(self, serializer):
        data = serializer.validated_data
        role = data.get('role')
        if data.get('custom_role'):
            role = data['custom_role'].base_role       # a role added on the form works like its base role
        self._check_target(role, adding=True)
        data.pop('role', None)
        email = data['email']
        with transaction.atomic():
            first, last = split_name(data['full_name'])
            user = User(username=email, email=email, role=role, first_name=first, last_name=last,
                        phone=data.get('phone') or None)
            user.set_unusable_password()  # the employee sets it via the emailed link
            if data.get('employment_status', 'ACTIVE') != 'ACTIVE':
                user.is_active = False
                user.is_active_employee = False
            user.save()
            emp = serializer.save(user=user, employee_id=data.get('employee_id') or next_employee_id())
            leave_balances_for(emp)
        self._mail(lambda: send_login_invite(user, emp, 'welcome'))

    # ---------- edit ----------
    def perform_update(self, serializer):
        request_user = self.request.user
        emp = serializer.instance
        user = emp.user
        data = serializer.validated_data
        new_role = data.pop('role', None)
        if data.get('custom_role'):
            new_role = data['custom_role'].base_role
        new_status = data.get('employment_status', emp.employment_status)
        is_own = user and user.pk == request_user.pk
        if not is_own:
            self._check_target(user.role if user else 'intern')
        if new_role and not (is_own and new_role == user.role):
            self._check_target(new_role)
        if new_role == 'intern' and (not user or user.role != 'intern'):
            raise ValidationError({'role': 'The Intern role is no longer used. Please choose another role.'})

        is_self = user and user.pk == request_user.pk
        if is_self and new_role and new_role != user.role:
            raise PermissionDenied('You cannot change your own role.')
        if is_self and new_status != 'ACTIVE':
            raise PermissionDenied('You cannot deactivate your own account.')
        if user and user.role == 'director' and ((new_role and new_role != 'director') or new_status != 'ACTIVE'):
            other_directors = User.objects.filter(role='director', is_active=True, is_active_employee=True).exclude(pk=user.pk)
            if not other_directors.exists():
                raise ValidationError({'detail': 'This is the only active Director. Add another Director first.'})

        if data.get('employee_id') == '':
            data.pop('employee_id')
        # Last working day (payroll pays up to it): set to today when someone stops being Active
        # without a date; cleared when they become Active again.
        if new_status != 'ACTIVE' and emp.employment_status == 'ACTIVE' and not data.get('last_working_day') \
                and not emp.last_working_day:
            from django.utils import timezone as _tz
            data['last_working_day'] = _tz.localdate()
        if new_status == 'ACTIVE' and emp.employment_status != 'ACTIVE':
            data['last_working_day'] = None
        old = {f: getattr(emp, f) for f in FIELD_LABELS if f != 'role'}
        old_role = user.role if user else None
        old_role_name = user.role_name() if user else None
        old_email = emp.email

        with transaction.atomic():
            emp = serializer.save()
            if user is None:  # legacy record without a login: create one now
                first, last = split_name(emp.full_name)
                user = User(username=emp.email, email=emp.email, role=new_role or 'intern', first_name=first, last_name=last)
                user.set_unusable_password()
                user.save()
                emp.user = user
                emp.save(update_fields=['user'])
                old_email = None
            first, last = split_name(emp.full_name)
            user.first_name, user.last_name = first, last
            user.email = user.username = emp.email
            user.phone = emp.phone or None
            if new_role:
                user.role = new_role
            active = emp.employment_status == 'ACTIVE'
            user.is_active = user.is_active_employee = active
            user.save()
            if not active:
                Token.objects.filter(user=user).delete()  # logged out everywhere, at once

        if old.get('employment_status') == 'ACTIVE' and emp.employment_status != 'ACTIVE':
            from .leaving import handle_leaving   # owner "fix all gap", 22 Dec 2026
            handle_leaving(emp, request_user)
        changes = [FIELD_LABELS[f] for f, v in old.items() if getattr(emp, f) != v]
        if user and user.role_name() != old_role_name:
            changes.append(f'Role: {user.role_name()}')
        if old_email is None or emp.email != old_email:
            self._mail(lambda: send_login_invite(user, emp, 'email_changed'))
        elif changes and emp.employment_status == 'ACTIVE':
            self._mail(lambda: send_profile_updated(user, emp, changes))

    # ---------- delete (owner, 17 Dec 2026: "add a delete button ... to delete the staffs") ----------
    @staticmethod
    def delete_problems(emp):
        """(blocks, warnings). Delete is only for people without history worth keeping (owner, 17 Dec 2026:
        "fix all gap"): anyone who has classes (as trainer or substitute) or a finalised salary slip must be
        set to Resigned instead. Warnings list what changes for other people."""
        from apps.meetings.models import MeetingActionItem
        from apps.payroll.models import Payslip
        from apps.tasks.models import Task
        from apps.training.models import ClassSchedule
        blocks, warnings = [], []
        classes = ClassSchedule.objects.filter(models.Q(trainer=emp) | models.Q(substitute_trainer=emp)).count()
        if classes:
            blocks.append(f'{classes} class(es) as trainer or substitute')
        slips = Payslip.objects.filter(employee=emp, run__status='FINALIZED').count()
        if slips:
            blocks.append(f'{slips} finalised salary slip(s)')
        open_tasks = Task.objects.filter(assignees=emp, is_personal=False).exclude(status__in=['COMPLETED', 'CANCELLED']).distinct()
        alone = [t for t in open_tasks.prefetch_related('assignees') if t.assignees.count() == 1]
        if alone:
            warnings.append(f'{len(alone)} open task(s) given only to them will have nobody assigned: '
                            + ', '.join(t.task_code for t in alone[:5])
                            + (' …' if len(alone) > 5 else ''))
        others = open_tasks.count() - len(alone)
        if others:
            warnings.append(f'They are taken off {others} open task(s) shared with others.')
        batches = list(emp.assigned_batches.exclude(status='COMPLETED').values_list('batch_id', flat=True))
        if batches:
            warnings.append('They are taken off as trainer of batch(es): ' + ', '.join(batches) + '.')
        reports = emp.direct_reports.count()
        if reports:
            warnings.append(f'{reports} person(s) who report to them will show no manager.')
        actions = MeetingActionItem.objects.filter(assignee=emp).count()
        if actions:
            warnings.append(f'Their {actions} meeting action point(s) are removed.')
        return blocks, warnings

    @action(detail=True, methods=['get'], url_path='delete-check')
    def delete_check(self, request, pk=None):
        emp = self.get_object()
        if not (is_director(request.user) or is_admin(request.user)):
            raise PermissionDenied('Only the Director or the Admin can delete an employee.')
        blocks, warnings = self.delete_problems(emp)
        return Response({'can_delete': not blocks, 'blocks': blocks, 'warnings': warnings})

    def perform_destroy(self, emp):
        """Remove a person for good: their login and everything that belongs to them (attendance, leave,
        daily reports, salary records and draft slips, their documents and files). Refused when they have
        classes or finalised salary slips (see delete_problems).
        Director: anyone except Admins; Admin: anyone except themselves. Never yourself, never the only
        active Director. The person's Employee ID must be sent as ?confirm= ."""
        user = self.request.user
        target = emp.user
        if not (is_director(user) or is_admin(user)):
            raise PermissionDenied('Only the Director or the Admin can delete an employee.')
        if target and target.pk == user.pk:
            raise PermissionDenied('You cannot delete your own account.')
        if not can_manage(user, target.role if target else 'intern'):
            raise PermissionDenied('Only the Admin can delete an Admin account.' if is_director(user)
                                   else 'You cannot delete this account.')
        if target and target.role == 'admin':
            raise PermissionDenied('The Admin account cannot be deleted.')
        if target and target.role == 'director' and target.is_active and emp.employment_status == 'ACTIVE':
            others = User.objects.filter(role='director', is_active=True, is_active_employee=True).exclude(pk=target.pk)
            if not others.exists():
                raise ValidationError({'detail': 'This is the only active Director. Add another Director first.'})
        blocks, _ = self.delete_problems(emp)
        if blocks:
            raise ValidationError({'detail': f'{emp.full_name} has ' + ' and '.join(blocks)
                                   + '. Set them to Resigned instead, so this history is kept.'})
        if (self.request.query_params.get('confirm') or '').strip().upper() != (emp.employee_id or '').upper():
            raise ValidationError({'detail': f'Type the Employee ID ({emp.employee_id}) to confirm.'})

        from apps.audit.recorder import log_event
        from apps.documents.models import DocumentFile
        from apps.notifications import signals as nsig
        from apps.payroll.models import Payslip
        label = f'{emp.full_name} ({emp.employee_id})'
        nsig.QUIET = True
        try:
            with transaction.atomic():
                docs = list(DocumentFile.objects.filter(owner_employee=emp))
                for d in docs:
                    try:
                        d.file.storage.delete(d.file.name)
                    except Exception:
                        pass
                DocumentFile.objects.filter(owner_employee=emp).delete()
                Payslip.objects.filter(employee=emp).delete()            # draft slips only (finalised ones block)
                from apps.tasks.models import Task
                Task.objects.filter(is_personal=True, created_by=emp).delete()   # their private to-dos (21 Dec 2026)
                emp.delete()
                if target is not None:
                    target.delete()
        finally:
            nsig.QUIET = False
        log_event('Employee deleted', 'Employees', '', label, request=self.request)

    @action(detail=True, methods=['post'], url_path='send-invite')
    def send_invite(self, request, pk=None):
        """Director: (re)send the 'set your password' email, e.g. link expired or password forgotten."""
        emp = self.get_object()
        if not (is_director(request.user) or is_admin(request.user))                 or not can_manage(request.user, emp.user.role if emp.user else 'intern'):
            raise PermissionDenied('The Director sends login emails; the Admin sends them only to Directors.')
        if not emp.user or emp.employment_status != 'ACTIVE':
            raise ValidationError({'detail': 'This employee is not active, so no login email can be sent.'})
        send_login_invite(emp.user, emp, 'resend')
        return Response({'detail': f'Login email sent to {emp.email}.'})

    @action(detail=True, methods=['post'], url_path='login-link')
    def login_link(self, request, pk=None):
        """Director: get the set-password link to pass on by hand (WhatsApp etc.).
        Only while real email is not set up; once SMTP works, use 'send-invite' instead."""
        emp = self.get_object()
        if not (is_director(request.user) or is_admin(request.user))                 or not can_manage(request.user, emp.user.role if emp.user else 'intern'):
            raise PermissionDenied('The Director gets login links; the Admin gets them only for Directors.')
        if real_email_on():
            raise ValidationError({'detail': 'Email is set up, so use "Resend" to email the link instead.'})
        if not emp.user or emp.employment_status != 'ACTIVE':
            raise ValidationError({'detail': 'This employee is not active.'})
        if emp.user_id == request.user.id:
            raise ValidationError({'detail': 'Use "Change Password" for your own account.'})
        days = settings.PASSWORD_RESET_TIMEOUT // 86400
        return Response({'link': set_password_link(emp.user), 'email': emp.email,
                         'detail': f'Send this link only to {emp.full_name}. It works once and expires in {days} days.'})

    def _mail(self, fn):
        try:
            fn()
        except Exception as exc:  # the record is saved; tell the Director the email failed
            self.mail_error = str(exc)

    def finalize_response(self, request, response, *args, **kwargs):
        err = getattr(self, 'mail_error', None)
        if err and isinstance(getattr(response, 'data', None), dict):
            response.data['email_warning'] = f'Saved, but the email could not be sent: {err}'
        return super().finalize_response(request, response, *args, **kwargs)
