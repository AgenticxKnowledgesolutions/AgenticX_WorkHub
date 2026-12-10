from django.db.models import Q
from rest_framework import serializers, viewsets, permissions
from rest_framework.decorators import action
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

from .models import AuditLog

# Audit log: Admin only (owner, 9 Dec 2026), read only (entries can't be edited or deleted in the app).


# Records that belong to a person (model label, field pointing at the Employee).
PERSONAL_MODELS = [
    ('attendance.AttendanceRecord', 'employee'), ('leave.LeaveRequest', 'employee'),
    ('leave.LeaveBalance', 'employee'), ('leave.CompOffCredit', 'employee'), ('leave.WFHRequest', 'employee'),
    ('documents.DocumentFile', 'owner_employee'), ('daily_reports.DailyReport', 'employee'),
]


def hide_admin_entries(user, qs):
    """Owner, 9 Dec 2026: the Admin sees everything, nobody sees the Admin's things.
    For the Director, leave out entries done by an Admin and entries about an Admin's own records."""
    if user.is_superuser or getattr(user, 'role', None) != 'director':
        return qs
    from django.apps import apps
    from apps.accounts.models import User
    from apps.employees.models import Employee
    admin_users = list(User.objects.filter(role='admin').values_list('pk', flat=True))
    if not admin_users:
        return qs
    hidden = Q(actor_id__in=admin_users)

    def about(model, ids):
        name = model._meta.verbose_name.title()
        return Q(action__in=[f'{name} created', f'{name} updated', f'{name} deleted'],
                 target_id__in=[str(i) for i in ids])

    hidden |= about(User, admin_users)
    admin_emps = list(Employee.objects.filter(user_id__in=admin_users).values_list('pk', flat=True))
    if admin_emps:
        hidden |= about(Employee, admin_emps)
        for label, field in PERSONAL_MODELS:
            try:
                model = apps.get_model(label)
            except LookupError:
                continue
            ids = list(model.objects.filter(**{f'{field}_id__in': admin_emps}).values_list('pk', flat=True))
            if ids:
                hidden |= about(model, ids)
    return qs.exclude(hidden)


class AuditLogSerializer(serializers.ModelSerializer):
    actor_email = serializers.CharField(source='actor.email', read_only=True)
    actor_name = serializers.SerializerMethodField()

    class Meta:
        model = AuditLog
        fields = '__all__'

    def get_actor_name(self, obj):
        u = obj.actor
        if not u:
            return 'System'
        emp = getattr(u, 'employee', None)
        return emp.full_name if emp else (u.get_full_name() or u.email)


class DirectorOrAdmin(permissions.BasePermission):
    # Owner, 9 Dec 2026: the audit log is for the Admin only (the name is kept for old imports).
    message = 'The audit log is available to the Admin only.'

    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and (u.is_superuser or u.role == 'admin'))


class AuditPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = 'page_size'
    max_page_size = 200


class AuditLogViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = AuditLogSerializer
    permission_classes = [DirectorOrAdmin]
    pagination_class = AuditPagination

    def get_queryset(self):
        qs = AuditLog.objects.select_related('actor', 'actor__employee').all()
        qs = hide_admin_entries(self.request.user, qs)
        p = self.request.query_params
        if p.get('module'):
            qs = qs.filter(module=p['module'])
        if p.get('actor'):
            qs = qs.filter(actor_id=p['actor'])
        if p.get('action'):
            qs = qs.filter(action__icontains=p['action'])
        if p.get('date_from'):
            qs = qs.filter(timestamp__date__gte=p['date_from'])
        if p.get('date_to'):
            qs = qs.filter(timestamp__date__lte=p['date_to'])
        if p.get('search'):
            q = p['search']
            qs = qs.filter(Q(target_label__icontains=q) | Q(details__icontains=q) | Q(action__icontains=q)
                           | Q(actor__email__icontains=q) | Q(actor__employee__full_name__icontains=q))
        return qs.order_by('-timestamp')

    @action(detail=False, methods=['get'], url_path='filters')
    def filter_options(self, request):
        """Values for the filter dropdowns: modules and people who appear in the log."""
        from apps.accounts.models import User
        base = hide_admin_entries(request.user, AuditLog.objects.all())
        modules = sorted(set(base.order_by().values_list('module', flat=True).distinct()))
        actor_ids = base.filter(actor__isnull=False).order_by().values_list('actor_id', flat=True).distinct()
        people = []
        for u in User.objects.filter(id__in=list(actor_ids)).select_related('employee'):
            emp = getattr(u, 'employee', None)
            people.append({'id': u.id, 'name': emp.full_name if emp else u.email})
        return Response({'modules': modules, 'people': sorted(people, key=lambda x: x['name'].lower())})
