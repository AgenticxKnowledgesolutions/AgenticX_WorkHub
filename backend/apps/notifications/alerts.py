"""Live "Needs attention" reminders, worked out each time from the current data (never stored),
so they disappear by themselves once the thing is done.

Everyone:      not punched in today, overdue tasks, tasks due today, meetings today, overdue action items
Staff:         today's daily report not submitted (from 4 PM it becomes urgent)
Trainers:      their past classes not marked completed
Director:      tasks waiting for approval, daily reports to review, all classes not marked, running
               batches without a trainer, leave requests waiting
Admin:         leave requests waiting, missing daily reports (view)
"""
from datetime import time, timedelta

from django.db.models import Q
from django.utils import timezone

from .services import CLASSES_LINK
from apps.accounts.timefmt import ampm

OPEN_TASK = ('ASSIGNED', 'ACKNOWLEDGED', 'IN_PROGRESS', 'PENDING', 'REWORK_REQUIRED')
OPEN_CLASS = ('SCHEDULED', 'IN_PROGRESS', 'RESCHEDULED')


def _a(key, title, message, link, level='WARNING', category='TASK'):
    return {'key': key, 'title': title, 'message': message, 'link': link, 'level': level, 'category': category}


def _plural(n, word):
    if n == 1:
        return f'1 {word}'
    if word == 'person':
        return f'{n} people'
    last = word.split()[-1]
    return f'{n} {word}{"es" if last.endswith(("s", "ch", "sh", "x")) else "s"}'


def build_alerts(user):
    from apps.accounts.permissions import get_employee
    from apps.attendance.models import AttendanceRecord
    from apps.daily_reports.models import DailyReport
    from apps.daily_reports.views import required_employees
    from apps.leave.models import LeaveRequest
    from apps.meetings.models import Meeting, MeetingActionItem
    from apps.tasks.models import Task
    from apps.training.models import Batch, ClassSchedule

    now = timezone.localtime()
    today = now.date()
    role = 'director' if user.is_superuser else user.role
    me = get_employee(user)
    from apps.attendance.holidays import is_working_day
    working_day = is_working_day(today)
    out = []

    on_leave = bool(me) and any(today.isoformat() not in (lv.revoked_dates or []) for lv in LeaveRequest.objects.filter(
        employee=me, status='APPROVED', half_day='', start_date__lte=today, end_date__gte=today))

    if me:
        # Attendance
        if working_day and not on_leave and now.time() >= (me.work_start or time(9, 30)) and not AttendanceRecord.objects.filter(
                employee=me, date=today, check_in_time__isnull=False).exists():
            out.append(_a('punch-in', "You haven't punched in today",
                          'Use the Punch button at the top to mark your attendance.', '/attendance', 'WARNING', 'ATTENDANCE'))

        # Forgot to check out (last 7 days, not yet corrected)
        missed = AttendanceRecord.objects.filter(employee=me, missed_check_out=True, check_out_time__isnull=True,
                                                 date__gte=today - timedelta(days=7)).order_by('-date').first()
        if missed:
            out.append(_a('my-missed-checkout', f'You did not check out on {missed.date:%a %d %b}',
                          'Your hours for that day are unknown. Ask the Director/Admin to correct it.',
                          '/attendance', 'WARNING', 'ATTENDANCE'))
        # Checked in, office closed, not checked out yet
        if now.time() >= (me.work_end or time(17, 0)) and AttendanceRecord.objects.filter(employee=me, date=today, check_in_time__isnull=False,
                                                              check_out_time__isnull=True).exists():
            out.append(_a('checkout-today', "Don't forget to check out",
                          'Use the Punch button at the top before you leave.', '/attendance', 'INFO', 'ATTENDANCE'))

        # Daily report (the Admin doesn't submit; the Director does since 10 Dec 2026)
        if role != 'admin' and required_employees(today).filter(id=me.id).exists() \
                and not DailyReport.objects.filter(employee=me, report_date=today).exists():
            late = now.hour >= 16
            out.append(_a('report-today', "Today's daily report is not submitted",
                          'Please submit it before you finish work.' if late else 'Remember to submit it before the end of the day.',
                          '/daily-reports', 'DANGER' if late else 'INFO', 'REPORT'))

        # My tasks
        mine = Task.objects.filter(assignees=me, status__in=OPEN_TASK).distinct()
        overdue = mine.filter(due_date__lt=today).count()
        if overdue:
            out.append(_a('tasks-overdue', f'{_plural(overdue, "task")} overdue', 'Past the due date and not yet submitted.',
                          '/tasks', 'DANGER'))
        due_today = mine.filter(due_date=today).count()
        if due_today:
            out.append(_a('tasks-today', f'{_plural(due_today, "task")} due today', 'Submit for review before the day ends.', '/tasks'))
        rework = mine.filter(status='REWORK_REQUIRED').count()
        if rework:
            out.append(_a('tasks-rework', f'{_plural(rework, "task")} need rework', 'They were sent back with feedback. Open them to see what to change.', '/tasks'))

        # Meetings today
        meetings = (Meeting.objects.filter(Q(participants=me) | Q(organizer=me), is_cancelled=False,
                                           date_time__date=today, date_time__gte=now - timedelta(minutes=30))
                    .distinct().order_by('date_time'))
        for m in meetings[:3]:
            out.append(_a(f'meeting-{m.id}', f'Meeting today at {ampm(timezone.localtime(m.date_time))}', m.title,
                          '/meetings', 'INFO', 'MEETING'))

        # Overdue meeting action items
        actions = MeetingActionItem.objects.filter(assignee=me, is_completed=False, converted_task__isnull=True,
                                                   due_date__lt=today).count()
        if actions:
            out.append(_a('actions-overdue', f'{_plural(actions, "meeting action item")} overdue',
                          'Mark them done in Meetings when finished.', '/meetings', 'WARNING', 'MEETING'))

        # Trainer: own classes not marked completed
        if role == 'trainer':
            unmarked = ClassSchedule.objects.filter(Q(trainer=me, substitute_trainer__isnull=True) | Q(substitute_trainer=me),
                                                    status__in=OPEN_CLASS).filter(
                Q(scheduled_date__lt=today) | Q(scheduled_date=today, end_time__lte=now.time())).count()
            if unmarked:
                out.append(_a('classes-unmarked', f'{_plural(unmarked, "class")} not marked completed',
                              'Mark each finished class completed and write the topics covered.', CLASSES_LINK, 'WARNING', 'CLASS'))
            upcoming = ClassSchedule.objects.filter(Q(trainer=me, substitute_trainer__isnull=True) | Q(substitute_trainer=me),
                                                    status__in=OPEN_CLASS, scheduled_date=today, start_time__gte=now.time()).order_by('start_time').first()
            if upcoming:
                out.append(_a('class-next', f'Next class at {ampm(upcoming.start_time)}',
                              f'{upcoming.batch.name}: {upcoming.topic}' + (f' • {upcoming.classroom or upcoming.batch.venue}' if (upcoming.classroom or upcoming.batch.venue) else ''),
                              CLASSES_LINK, 'INFO', 'CLASS'))

    # Leaders
    if role in ('director', 'admin'):
        from apps.leave.models import WFHRequest
        # Owner, 9 Dec 2026: the Director's own requests wait for the Admin; the Admin's need no approval.
        def _waiting(qs):
            qs = qs.filter(status='PENDING')
            if me:
                qs = qs.exclude(employee=me)
            return qs.exclude(employee__user__role__in=['director', 'admin']) if role == 'director' else qs
        pending_wfh = _waiting(WFHRequest.objects).count()
        if pending_wfh:
            out.append(_a('wfh-pending', f'{_plural(pending_wfh, "work-from-home request")} waiting',
                          'Approve or reject them in Leave > Work from home.', '/leave?tab=wfh', 'WARNING', 'LEAVE'))
        pending_leave = _waiting(LeaveRequest.objects).count()
        if pending_leave:
            out.append(_a('leave-pending', f'{_plural(pending_leave, "leave request")} waiting for approval',
                          'Approve or reject them in Leave.', '/leave', 'WARNING', 'LEAVE'))
        if working_day and now.hour >= 17:
            req = required_employees(today)
            if role == 'director':
                req = req.exclude(user=user)
            missing = req.exclude(id__in=DailyReport.objects.filter(report_date=today).values('employee_id')).count()
            if missing:
                out.append(_a('reports-missing', f'{_plural(missing, "daily report")} missing today',
                              'See who has not submitted.', '/daily-reports', 'INFO', 'REPORT'))

    if role in ('director', 'admin'):
        from apps.training.checks import class_problems
        probs = class_problems()
        if probs:
            reasons = sorted({r.split(' (')[0] if r.startswith('Holiday') else r for _, r in probs})
            out.append(_a('classes-problem', f'{_plural(len(probs), "upcoming class")} need a change',
                          '; '.join(reasons[:3]) + ('…' if len(reasons) > 3 else '') + '. Give a substitute, move or cancel them.',
                          CLASSES_LINK, 'DANGER', 'CLASS'))
        # Logic-gap fix: forgot to check out yesterday (or earlier this week).
        from apps.accounts.permissions import hide_admin_attendance
        missed = hide_admin_attendance(user, AttendanceRecord.objects.filter(
            missed_check_out=True, date__gte=today - timedelta(days=7), check_out_time__isnull=True)).count()
        if missed:
            out.append(_a('missed-checkout', f'{_plural(missed, "missed check-out")} in the last 7 days',
                          'Hours are unknown for those days. Correct them in the Attendance register.',
                          '/attendance', 'INFO', 'ATTENDANCE'))

    if role == 'admin':
        from apps.payroll.models import SalaryAdvance
        n = SalaryAdvance.objects.filter(status='PENDING').count()
        if n:
            out.append(_a('advances-waiting', f'{_plural(n, "salary advance request")} waiting',
                          'Approve or reject them in Payroll > Advances.', '/payroll?tab=advances', 'WARNING', 'PAYROLL'))
        from apps.attendance.models import OfficeLocation
        if not OfficeLocation.objects.filter(is_active=True).exists():
            out.append(_a('office-location', 'Set the office location for attendance',
                          'Until it is set, office check-in is not checked against the office. Open Attendance and use "Office location".',
                          '/attendance', 'WARNING', 'ATTENDANCE'))

    if role in ('director', 'admin'):
        # Only the tasks this person may approve (owner, 21 Dec 2026: nobody reviews their own work;
        # the Director's own tasks go to the Admin).
        from apps.tasks.views import can_review_task
        to_approve = sum(1 for t in Task.objects.filter(status='SUBMITTED_FOR_REVIEW', is_personal=False)
                         .select_related('created_by__user').prefetch_related('assignees') if can_review_task(user, t))
        if to_approve:
            out.append(_a('tasks-review', f'{_plural(to_approve, "task")} waiting for your approval',
                          'Approve or send back for rework.', '/tasks', 'WARNING'))

    if role == 'director':
        to_review = DailyReport.objects.filter(reviewed_at__isnull=True, report_date__gte=today - timedelta(days=7)).count()
        if to_review:
            out.append(_a('reports-review', f'{_plural(to_review, "daily report")} to review',
                          'From the last 7 days.', '/daily-reports', 'INFO', 'REPORT'))
        help_needed = DailyReport.objects.filter(reviewed_at__isnull=True, report_date__gte=today - timedelta(days=7)) \
            .exclude(blockers='').count()
        if help_needed:
            out.append(_a('reports-help', f'{_plural(help_needed, "person")} asked for help',
                          'Their daily report lists a problem or blocker.', '/daily-reports', 'DANGER', 'REPORT'))
        unmarked = ClassSchedule.objects.filter(status__in=OPEN_CLASS, scheduled_date__lt=today).count()
        if unmarked:
            out.append(_a('classes-unmarked-all', f'{_plural(unmarked, "past class")} not marked by trainers',
                          'Open the schedule, "Needs attention" view.', CLASSES_LINK, 'WARNING', 'CLASS'))
        no_trainer = Batch.objects.filter(status__in=('UPCOMING', 'ONGOING'), assigned_trainers__isnull=True).count()
        if no_trainer:
            out.append(_a('batches-no-trainer', f'{_plural(no_trainer, "running batch")} without a trainer',
                          'Assign a trainer in LMS & Training > Batches.', '/training?view=courses&tab=batches', 'WARNING', 'CLASS'))

    order = {'DANGER': 0, 'WARNING': 1, 'INFO': 2}
    out.sort(key=lambda x: order.get(x['level'], 3))
    return out
