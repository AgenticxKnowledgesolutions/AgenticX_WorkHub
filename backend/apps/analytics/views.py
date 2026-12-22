from django.db.models import Q
from rest_framework import views, permissions
from apps.accounts.permissions import IsDirectorOrAdmin
from rest_framework.response import Response
from django.utils import timezone
from apps.employees.models import Employee
from apps.tasks.models import Task
from apps.training.models import Batch, ClassSchedule
from apps.attendance.models import AttendanceRecord
from apps.daily_reports.models import DailyReport
from apps.leave.models import LeaveRequest
from apps.accounts.timefmt import ampm

class DashboardOverviewView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        today = timezone.localdate()

        # Employee counts
        total_employees = Employee.objects.count()
        active_employees = Employee.objects.filter(employment_status='ACTIVE').count()

        # Tasks breakdown
        all_tasks = Task.objects.filter(is_personal=False)   # personal to-dos are private (21 Dec 2026)
        tasks_total = all_tasks.count()
        tasks_in_progress = all_tasks.filter(status='IN_PROGRESS').count()
        tasks_review = all_tasks.filter(status='SUBMITTED_FOR_REVIEW').count()
        tasks_rework = all_tasks.filter(status='REWORK_REQUIRED').count()
        tasks_completed = all_tasks.filter(status='COMPLETED').count()
        tasks_pending = all_tasks.filter(status='PENDING').count()
        tasks_assigned = all_tasks.filter(status__in=['ASSIGNED', 'ACKNOWLEDGED']).count()
        tasks_overdue = all_tasks.filter(due_date__lt=today).exclude(status__in=['COMPLETED', 'CANCELLED']).count()

        # LMS / Training breakdown
        Batch.refresh_statuses()
        active_batches = Batch.objects.filter(status='ONGOING')
        batches_count = active_batches.count()
        total_students = sum([b.student_count for b in active_batches])

        todays_classes = ClassSchedule.objects.filter(scheduled_date=today)
        todays_classes_count = todays_classes.count()
        completed_classes_today = todays_classes.filter(status='COMPLETED').count()

        # Attendance breakdown today
        from apps.accounts.permissions import hide_admin_attendance
        todays_attendance = hide_admin_attendance(request.user, AttendanceRecord.objects.filter(date=today))
        present_count = todays_attendance.filter(status='PRESENT').count()
        late_count = todays_attendance.filter(is_late=True).count()
        wfh_count = todays_attendance.filter(status='WFH').count()
        leave_count = todays_attendance.filter(status='LEAVE').count()

        # Pending Leave requests
        # Leave waiting for THIS person to approve (owner, 9 Dec 2026: the Director's own goes to the Admin).
        waiting = LeaveRequest.objects.filter(status='PENDING')
        if request.user.role == 'director':
            waiting = waiting.exclude(employee__user__role__in=['director', 'admin'])
        elif getattr(request.user, 'employee', None):
            waiting = waiting.exclude(employee=request.user.employee)
        pending_leaves = waiting.count()

        # Daily Reports missing today
        # Same rule as the Daily Reports page: who must submit today (not Director/Admin, not Sunday, not on leave).
        from apps.daily_reports.views import missing_summary
        _required, _submitted, _missing = missing_summary(today, request.user)
        submitted_reports_today = len([e for e in _required if e.id in _submitted])
        missing_reports_today = len(_missing)

        return Response({
            'date': today.isoformat(),
            'employees': {
                'total': total_employees,
                'active': active_employees,
            },
            'tasks': {
                'total': tasks_total,
                'assigned': tasks_assigned,
                'in_progress': tasks_in_progress,
                'review_queue': tasks_review,
                'rework_required': tasks_rework,
                'completed': tasks_completed,
                'pending': tasks_pending,
                'overdue': tasks_overdue,
            },
            'training': {
                'active_batches': batches_count,
                'total_students_enrolled': total_students,
                'classes_scheduled_today': todays_classes_count,
                'classes_completed_today': completed_classes_today,
            },
            'attendance': {
                'present': present_count,
                'late': late_count,
                'wfh': wfh_count,
                'leave': leave_count,
                'recorded_today': todays_attendance.count(),
            },
            'operations': {
                'pending_leave_approvals': pending_leaves,
                'missing_daily_reports_today': missing_reports_today,
                'submitted_daily_reports_today': submitted_reports_today,
            }
        })

import csv
from apps.accounts.security import safe_csv_writer
from django.http import HttpResponse

class ExportTasksCSVView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="AgenticX_Tasks_Report.csv"'

        writer = safe_csv_writer(response)
        writer.writerow(['Task Code', 'Title', 'Category', 'Priority', 'Status', 'Assignees', 'Due Date', 'Completed At'])

        # Same visibility as the Tasks page: Director/Admin get all, others only their own.
        from apps.tasks.views import visible_tasks
        tasks = visible_tasks(request.user, Task.objects.prefetch_related('assignees').all())   # others' personal to-dos left out
        if not (request.user.is_superuser or request.user.role in ('director', 'admin')):
            me = getattr(request.user, 'employee', None)
            tasks = tasks.filter(Q(assignees=me) | Q(created_by=me)).distinct() if me else tasks.none()
        for t in tasks:
            assignees = ', '.join([a.full_name for a in t.assignees.all()])
            writer.writerow([t.task_code, t.title, t.category, t.priority, t.status, assignees, t.due_date, t.completed_at or ''])

        return response

class ExportAttendanceCSVView(views.APIView):
    # The attendance register is visible to Director/Admin only.
    permission_classes = [IsDirectorOrAdmin]

    def get(self, request):
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="AgenticX_Attendance_Report.csv"'

        writer = safe_csv_writer(response)
        writer.writerow(['Date', 'Employee ID', 'Employee Name', 'Department', 'Check-In', 'Check-Out', 'Total Hours', 'Status', 'Working Hours', 'Is Late', 'Late Minutes', 'Left Early', 'Early Minutes'])

        from apps.accounts.permissions import hide_admin_attendance
        records = hide_admin_attendance(request.user, AttendanceRecord.objects.select_related('employee', 'employee__department').all())
        for r in records:
            writer.writerow([
                r.date,
                r.employee.employee_id,
                r.employee.full_name,
                r.employee.department.name if r.employee.department else '',
                ampm(r.check_in_time),
                ampm(r.check_out_time),
                r.total_hours,
                r.status,
                f'{ampm(r.shift_start)}-{ampm(r.shift_end)}' if r.shift_start and r.shift_end else '',
                'Yes' if r.is_late else 'No',
                r.late_minutes,
                'Yes' if r.left_early else 'No',
                r.early_minutes,
            ])

        return response

class ExportDailyReportsCSVView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="AgenticX_Daily_Reports.csv"'

        writer = safe_csv_writer(response)
        writer.writerow(['Report Date', 'Employee ID', 'Employee Name', 'Completed Work', 'In Progress', 'Pending', 'Blockers', 'Tomorrow Plan', 'Classes Conducted'])

        # Director/Admin: everyone's reports. Others: only their own.
        reports = DailyReport.objects.select_related('employee').all()
        if not (request.user.is_superuser or request.user.role in ('director', 'admin')):
            me = getattr(request.user, 'employee', None)
            reports = reports.filter(employee=me) if me else reports.none()
        for rep in reports:
            writer.writerow([
                rep.report_date,
                rep.employee.employee_id,
                rep.employee.full_name,
                rep.completed_work,
                rep.in_progress_work,
                rep.pending_work,
                rep.blockers,
                rep.tomorrow_plan,
                rep.classes_conducted
            ])

        return response

class ExportTrainingCSVView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="AgenticX_Training_Schedules.csv"'

        writer = safe_csv_writer(response)
        writer.writerow(['Batch ID', 'Batch Name', 'Topic', 'Scheduled Date', 'Start Time', 'End Time', 'Trainer', 'Substitute Trainer', 'Status', 'Students Present', 'Notes'])

        # Director/Admin: all classes. Trainer: own classes. Others: no access.
        classes = ClassSchedule.objects.select_related('batch', 'trainer', 'substitute_trainer').all()
        if not (request.user.is_superuser or request.user.role in ('director', 'admin')):
            me = getattr(request.user, 'employee', None)
            if request.user.role != 'trainer' or me is None:
                return HttpResponse('You do not have access to training data.', status=403)
            classes = classes.filter(Q(trainer=me) | Q(substitute_trainer=me))
        for c in classes:
            writer.writerow([
                c.batch.batch_id,
                c.batch.name,
                c.topic,
                c.scheduled_date,
                c.start_time,
                c.end_time,
                c.trainer.full_name,
                c.substitute_trainer.full_name if c.substitute_trainer else '',
                c.status,
                c.students_present_count or '',
                c.completion_notes
            ])

        return response


