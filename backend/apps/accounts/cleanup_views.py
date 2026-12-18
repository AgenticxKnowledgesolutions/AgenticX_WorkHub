"""Admin-only 'Data clean-up' API for testing (owner, 9 Dec 2026). See cleanup.py."""
from rest_framework import permissions, status, views
from rest_framework.response import Response

from apps.audit.recorder import log_event
from . import cleanup


class AdminOnly(permissions.BasePermission):
    message = 'Only the Admin can clean up data.'

    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and (u.is_superuser or u.role == 'admin'))


def _off():
    return Response({'detail': 'Data clean-up is switched off on this server.'}, status=status.HTTP_403_FORBIDDEN)


def _confirmed(request):
    return (request.data.get('confirm') or '').strip().upper() == 'DELETE'


class CleanupView(views.APIView):
    """GET: what can be cleared, with counts. POST {categories: [...], confirm: 'DELETE'}: clear them."""
    permission_classes = [AdminOnly]

    def get(self, request):
        from apps.employees.models import Employee
        people = [{'id': e.id, 'name': e.full_name, 'employee_id': e.employee_id, 'role': e.user.role_name() if e.user else '',
                   'email': e.email}
                  for e in Employee.objects.select_related('user').exclude(user=request.user).order_by('full_name')]
        return Response({
            'enabled': cleanup.enabled(),
            'categories': [{'key': k, 'label': lab, 'help': hlp} for k, (lab, hlp) in cleanup.CATEGORIES.items()],
            'counts': cleanup.counts(),
            'people': people,
        })

    def post(self, request):
        if not cleanup.enabled():
            return _off()
        keys = [k for k in (request.data.get('categories') or []) if k in cleanup.CATEGORIES]
        if not keys:
            return Response({'detail': 'Choose what to delete.'}, status=status.HTTP_400_BAD_REQUEST)
        if not _confirmed(request):
            return Response({'detail': 'Type DELETE to confirm.'}, status=status.HTTP_400_BAD_REQUEST)
        backup = cleanup.backup_database()
        done = cleanup.clear_categories(keys)
        log_event('Test data cleared', 'Accounts', '', ', '.join(cleanup.CATEGORIES[k][0] for k in keys),
                  details=f'Backup: {backup}' if backup else '', request=request)
        detail = 'Deleted.'
        if done.pop('reports_from_today', False):
            detail += ' Daily reports now count from today: earlier days never show as missing.'
        if done.pop('lop_paused', False):
            detail += (' The "No check-in = Loss of Pay" rule is now paused: set its start date again on the'
                       ' Attendance page when real use starts.')
        return Response({'detail': detail, 'done': done, 'backup': backup})


class CleanupPersonView(views.APIView):
    """POST {employee: id, confirm: 'DELETE'}: remove one person and everything that belongs to them."""
    permission_classes = [AdminOnly]

    def post(self, request):
        if not cleanup.enabled():
            return _off()
        from apps.employees.models import Employee
        emp = Employee.objects.select_related('user').filter(pk=request.data.get('employee')).first()
        if emp is None:
            return Response({'detail': 'Choose a person.'}, status=status.HTTP_400_BAD_REQUEST)
        if emp.user_id == request.user.id:
            return Response({'detail': 'You cannot delete your own account.'}, status=status.HTTP_400_BAD_REQUEST)
        if not _confirmed(request):
            return Response({'detail': 'Type DELETE to confirm.'}, status=status.HTTP_400_BAD_REQUEST)
        name = f'{emp.full_name} ({emp.employee_id})'
        backup = cleanup.backup_database()
        cleanup.delete_person(emp)
        log_event('Person deleted (test clean-up)', 'Accounts', '', name,
                  details=f'Backup: {backup}' if backup else '', request=request)
        return Response({'detail': f'{name} and all their records were deleted.', 'backup': backup})
