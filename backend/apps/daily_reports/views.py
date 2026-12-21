from datetime import date

from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import viewsets, permissions
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from apps.accounts.permissions import get_employee
from apps.employees.models import Employee
from .models import DailyReport
from .serializers import DailyReportSerializer
from apps.accounts.timefmt import ampm

# Daily work report rules (owner decision, 26 Nov 2026):
# - Director: sees all reports and the missing list; reviews reports (mark reviewed + comment).
# - Admin: sees all reports and the missing list, view only.
# - Everyone else (Manager, Trainer, Receptionist, Intern): submits their OWN report for today,
#   may edit it the same day until it is reviewed, and sees only their own reports.
# - Who must submit: active employees except Director and Admin, on working days (not Sunday),
#   and not when on approved leave that day. One report per person per day. Never deleted.

# Owner, 16 Dec 2026: report rules are for staff only; the Director and Admin don't submit
# (10-15 Dec 2026 the Director submitted to the Admin).
EXEMPT_ROLES = ('director', 'admin')


def sees_all_reports(user):
    return user.is_superuser or user.role in ('director', 'admin')


def is_director(user):
    return user.is_superuser or user.role == 'director'


def can_review(user, report):
    """Director reviews staff reports; the Admin reviews the Director's (owner, 10 Dec 2026). Never your own."""
    me = get_employee(user)
    if me is not None and report.employee_id == me.id:
        return False
    owner_role = report.employee.user.role if report.employee.user_id else ''
    if user.role == 'admin':
        return owner_role == 'director'
    return is_director(user) and owner_role not in ('director', 'admin')


REPORTS_START_KEY = 'reports_start_date'


def required_employees(day):
    """Employees who must submit a report on `day`."""
    from apps.attendance.holidays import is_working_day
    if not is_working_day(day):  # Sunday / holiday = off
        return Employee.objects.none()
    # 18 Dec 2026: nothing before the "reports start" day counts (set when test reports are cleared).
    from apps.attendance.models import AppSetting
    from datetime import date as _date
    raw = AppSetting.objects.filter(key=REPORTS_START_KEY).values_list('value', flat=True).first()
    try:
        if raw and day < _date.fromisoformat(raw):
            return Employee.objects.none()
    except ValueError:
        pass
    from django.db.models import Q
    # Active now, or (for past days) still working then: people who left later still count for
    # the days they missed (their last working day decides).
    who = Q(employment_status='ACTIVE', user__is_active=True)
    if day < timezone.localdate():
        who |= Q(last_working_day__gte=day)
    from apps.leave.models import LeaveRequest
    on_leave = [lv.employee_id for lv in LeaveRequest.objects.filter(status='APPROVED', start_date__lte=day,
                                                                      end_date__gte=day, half_day='')
                if day.isoformat() not in (lv.revoked_dates or [])]   # revoked days: they came to work
    return (Employee.objects.select_related('department', 'designation', 'user')
            .filter(who, user__isnull=False,
                    date_of_joining__lte=day,
                    # Owner, 18 Dec 2026: only from the day they were added to WorkHub; days before that
                    # can't be reported (past reports can't be added), so they never count as missing.
                    created_at__date__lte=day)
            .exclude(user__role__in=EXEMPT_ROLES)
            .exclude(id__in=on_leave)
            .order_by('full_name'))


def missing_summary(day, viewer=None):
    required = required_employees(day)
    if viewer is not None and viewer.role == 'director':
        required = required.exclude(user=viewer)   # the Director's own report is followed by the Admin
    submitted_ids = set(DailyReport.objects.filter(report_date=day).values_list('employee_id', flat=True))
    missing = [e for e in required if e.id not in submitted_ids]
    return required, submitted_ids, missing


OPEN_TASK_STATUSES = ('ASSIGNED', 'ACKNOWLEDGED', 'IN_PROGRESS', 'PENDING', 'REWORK_REQUIRED', 'SUBMITTED_FOR_REVIEW')


def today_context(me, today):
    """Helper facts shown next to the report form so people can fill it quickly:
    their attendance, tasks and classes for today, and this month's submission record."""
    from django.db.models import Q
    from apps.attendance.models import AttendanceRecord
    from apps.tasks.models import Task
    from apps.training.models import ClassSchedule

    att = AttendanceRecord.objects.filter(employee=me, date=today).first()
    my_tasks = Task.objects.filter(assignees=me).distinct()
    done = my_tasks.filter(status='COMPLETED', completed_at__date=today)
    open_tasks = my_tasks.filter(status__in=OPEN_TASK_STATUSES).order_by('due_date')[:15]
    task = lambda t: {'code': t.task_code, 'title': t.title, 'status': t.get_status_display(),
                      'due_date': t.due_date.isoformat() if t.due_date else None}
    classes = (ClassSchedule.objects.select_related('batch', 'batch__course')
               .filter(scheduled_date=today).filter(Q(trainer=me) | Q(substitute_trainer=me))
               .exclude(status='CANCELLED').order_by('start_time'))

    # This month, from the 1st (or joining date) up to yesterday, plus today if already submitted.
    start = today.replace(day=1)
    if me.date_of_joining and me.date_of_joining > start:
        start = me.date_of_joining
    added = timezone.localtime(me.created_at).date() if me.created_at else None
    if added and added > start:
        start = added
    submitted_days = set(DailyReport.objects.filter(employee=me, report_date__gte=start, report_date__lte=today)
                         .values_list('report_date', flat=True))
    required_days, missed = 0, []
    day = start
    from datetime import timedelta
    while day < today:
        if required_employees(day).filter(id=me.id).exists():
            required_days += 1
            if day not in submitted_days:
                missed.append(day.isoformat())
        day += timedelta(days=1)
    submitted_count = required_days - len(missed)
    if today in submitted_days or required_employees(today).filter(id=me.id).exists():
        required_days += 1                      # today counts once it's sent (or is due)
        submitted_count += 1 if today in submitted_days else 0

    return {
        'attendance': {
            'check_in': att.check_in_time.strftime('%H:%M') if att and att.check_in_time else None,
            'check_out': att.check_out_time.strftime('%H:%M') if att and att.check_out_time else None,
            'status': att.get_status_display() if att else None,
        },
        'tasks_completed_today': [task(t) for t in done],
        'tasks_open': [task(t) for t in open_tasks],
        'classes_today': [{
            'time': f"{ampm(c.start_time)}-{ampm(c.end_time)}",
            'batch': c.batch.name, 'course': c.batch.course.title, 'topic': c.topic,
            'status': c.get_status_display(), 'substitute': c.substitute_trainer_id == me.id,
        } for c in classes],
        'month': {
            'required_days': required_days,
            'submitted_days': submitted_count,
            'missed_dates': missed,
        },
    }


class DailyReportViewSet(viewsets.ModelViewSet):
    serializer_class = DailyReportSerializer
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ['get', 'post', 'put', 'patch', 'delete', 'head', 'options']  # delete: Director/Admin (owner, 9 Dec 2026)

    def get_queryset(self):
        qs = DailyReport.objects.select_related('employee', 'employee__department', 'employee__designation',
                                                'reviewed_by').all()
        user = self.request.user
        if not sees_all_reports(user):
            me = get_employee(user)
            if me is None:
                return qs.none()
            qs = qs.filter(employee=me)
        p = self.request.query_params
        if p.get('mine') == '1':   # "My report" history (the Director also submits, 10 Dec 2026)
            me = get_employee(user)
            qs = qs.filter(employee=me) if me else qs.none()
        if p.get('date'):
            qs = qs.filter(report_date=p['date'])
        if p.get('employee'):
            qs = qs.filter(employee_id=p['employee'])
        if p.get('department'):
            qs = qs.filter(employee__department_id=p['department'])
        return qs

    def perform_create(self, serializer):
        me = get_employee(self.request.user)
        if me is None:
            raise ValidationError({'detail': 'Your login is not linked to an employee profile. Contact the Director.'})
        today = timezone.localdate()
        if DailyReport.objects.filter(employee=me, report_date=today).exists():
            raise ValidationError({'detail': "You have already submitted today's report. Open it from \"My Reports\" to edit it."})
        serializer.save(employee=me, report_date=today)

    def perform_update(self, serializer):
        report = serializer.instance
        me = get_employee(self.request.user)
        if me is None or report.employee_id != me.id:
            raise PermissionDenied('You can only edit your own report.')
        if report.report_date != timezone.localdate():
            raise ValidationError({'detail': 'A report can only be edited on the same day.'})
        if report.reviewed_at:
            raise ValidationError({'detail': 'This report has already been reviewed and cannot be changed.'})
        serializer.save()

    def perform_destroy(self, report):
        if not sees_all_reports(self.request.user):
            raise PermissionDenied('Only the Director and Admin can delete daily reports.')
        # The Director's own report is reviewed by the Admin, so only the Admin may delete it (10 Dec 2026).
        me = get_employee(self.request.user)
        if self.request.user.role != 'admin' and me is not None and report.employee_id == me.id:
            raise PermissionDenied('Only the Admin can delete your own report.')
        report.delete()   # the audit log records it; the person then shows as missing for that day

    @action(detail=False, methods=['get'], url_path='today')
    def my_today(self, request):
        """The logged-in person's report for today (or null), and whether they must submit."""
        me = get_employee(request.user)
        today = timezone.localdate()
        report = DailyReport.objects.filter(employee=me, report_date=today).first() if me else None
        must = bool(me) and required_employees(today).filter(id=me.id).exists()
        return Response({'date': today.isoformat(), 'required': must,
                         'report': DailyReportSerializer(report).data if report else None,
                         'context': today_context(me, today) if me else None})

    @action(detail=True, methods=['post'], url_path='review')
    def review(self, request, pk=None):
        report = self.get_object()
        if not can_review(request.user, report):
            raise PermissionDenied("The Director reviews staff reports and the Admin reviews the Director's. You can't review your own.")
        report.review_comment = (request.data.get('comment') or '').strip()
        report.reviewed_by = request.user
        report.reviewed_at = timezone.now()
        report.save(update_fields=['review_comment', 'reviewed_by', 'reviewed_at', 'updated_at'])
        return Response(DailyReportSerializer(report).data)

    @action(detail=False, methods=['get'], url_path='missing')
    def missing_reports(self, request):
        if not sees_all_reports(request.user):
            raise PermissionDenied('Only the Director and Admin can see missing reports.')
        day = parse_date(request.query_params.get('date') or '') or timezone.localdate()
        if day > timezone.localdate():
            raise ValidationError({'detail': 'Choose today or an earlier date.'})
        required, submitted_ids, missing = missing_summary(day, request.user)
        return Response({
            'date': day.isoformat(),
            'is_sunday': day.weekday() == 6,
            'total_required': len(required),
            'submitted_count': len([e for e in required if e.id in submitted_ids]),
            'missing_count': len(missing),
            'missing_employees': [
                {
                    'id': e.id, 'employee_id': e.employee_id, 'full_name': e.full_name,
                    'role': e.user.role_name() if e.user else '',
                    'department': e.department.name if e.department else None,
                    'designation': e.designation.title if e.designation else None,
                }
                for e in missing
            ],
        })
