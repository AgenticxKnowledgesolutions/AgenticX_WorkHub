"""What happens when someone stops being Active (owner "fix all gap", 22 Dec 2026).

- Waiting leave and WFH requests are cancelled; approved leave / WFH days after the last working day are
  taken off (leave days go back to the balance through the normal revoke).
- The Director (and a Manager who gave them a task) is told about open tasks only they had and about the
  people who report to them, so the work and the manager can be given to someone else.
"""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone


def handle_leaving(emp, by_user):
    from apps.leave.models import LeaveRequest, WFHRequest
    from apps.leave.views import revoke_leave_days, rebalance_lop
    from apps.attendance.holidays import working_days

    last = emp.last_working_day
    reason = 'Cancelled: the employee is no longer active.'
    done = {'leave': 0, 'wfh': 0, 'advance': 0}
    with transaction.atomic():
        for lv in LeaveRequest.objects.select_for_update().filter(employee=emp, status='PENDING'):
            done['leave'] += 1
            lv.status = 'CANCELLED'
            lv.review_remarks = reason
            lv.save()
        if last:
            for lv in LeaveRequest.objects.select_for_update().filter(employee=emp, status='APPROVED', end_date__gt=last):
                # Only days still ahead: past days are already unpaid after leaving (payroll), and their
                # attendance must not turn into "Present".
                start = max(lv.start_date, last + timedelta(days=1), timezone.localdate())
                after = [d for d in working_days(start, lv.end_date) if d.isoformat() not in (lv.revoked_dates or [])]
                if after:
                    try:
                        revoke_leave_days(lv, after, by_user, 'After the last working day.')
                        done['leave'] += 1
                    except Exception:
                        pass
        for w in WFHRequest.objects.select_for_update().filter(employee=emp, status='PENDING'):
            done['wfh'] += 1
            w.status = 'CANCELLED'
            w.review_remarks = reason
            w.save()
        if last:
            for w in WFHRequest.objects.select_for_update().filter(employee=emp, status='APPROVED', end_date__gt=last):
                done['wfh'] += 1
                if w.start_date > last:
                    w.status = 'CANCELLED'
                    w.review_remarks = reason
                else:
                    w.end_date = last
                    w.total_days = max(1, len(working_days(w.start_date, last)))
                w.save()
        # A salary advance still waiting is cancelled (approved ones are recovered from the final salary).
        try:
            from apps.payroll.models import SalaryAdvance
            for adv in SalaryAdvance.objects.select_for_update().filter(employee=emp, status='PENDING'):
                adv.status = 'CANCELLED'
                adv.review_note = reason
                adv.save()
                done['advance'] += 1
        except Exception:
            pass
        for year in {lv.start_date.year for lv in LeaveRequest.objects.filter(employee=emp, leave_type__code='CL')}:
            try:
                rebalance_lop(emp, year)
            except Exception:
                pass
    _tell_about_open_work(emp, done)


def _tell_about_open_work(emp, done=None):
    from apps.employees.models import Employee
    from apps.notifications.services import notify, leaders
    from apps.tasks.models import Task

    open_tasks = [t for t in Task.objects.filter(assignees=emp, is_personal=False)
                  .exclude(status__in=['COMPLETED', 'CANCELLED']).prefetch_related('assignees').select_related('created_by__user')
                  if t.assignees.count() == 1]
    reports = list(Employee.objects.filter(reporting_manager=emp, employment_status='ACTIVE').values_list('full_name', flat=True))
    # 22 Dec 2026 gap fix: the full hand-over list.
    from django.db.models import Q
    from apps.meetings.models import MeetingActionItem
    from apps.training.models import Batch, ClassSchedule
    today = timezone.localdate()
    classes = ClassSchedule.objects.filter(Q(trainer=emp, substitute_trainer__isnull=True) | Q(substitute_trainer=emp),
                                           scheduled_date__gte=today, status__in=['SCHEDULED', 'IN_PROGRESS', 'RESCHEDULED']).count()
    alone_batches = [b.batch_id for b in Batch.objects.filter(assigned_trainers=emp, end_date__gte=today).exclude(status='COMPLETED')
                     .prefetch_related('assigned_trainers')
                     if not any(t.employment_status == 'ACTIVE' and t.id != emp.id for t in b.assigned_trainers.all())]
    actions = MeetingActionItem.objects.filter(assignee=emp, is_completed=False, converted_task__isnull=True).count()
    given = [t.task_code for t in Task.objects.filter(created_by=emp, is_personal=False)
             .exclude(status__in=['COMPLETED', 'CANCELLED']).exclude(assignees=emp)]
    done = done or {}
    cancelled = [f'{n} {what}' for what, n in (('leave request(s)', done.get('leave', 0)), ('work-from-home request(s)', done.get('wfh', 0)),
                                               ('salary advance request(s)', done.get('advance', 0))) if n]
    if not any([open_tasks, reports, classes, alone_batches, actions, given, cancelled]):
        return
    parts = []
    if open_tasks:
        codes = ', '.join(t.task_code for t in open_tasks[:8]) + (' …' if len(open_tasks) > 8 else '')
        parts.append(f'{len(open_tasks)} open task(s) only they were doing: {codes}. Give them to someone else or cancel them.')
    if reports:
        names = ', '.join(reports[:8]) + (' …' if len(reports) > 8 else '')
        parts.append(f'{len(reports)} person(s) report to them: {names}. Choose a new "Reports to" on People.')
    if classes:
        parts.append(f'{classes} upcoming class(es) they were teaching: give them a substitute (LMS, Needs attention).')
    if alone_batches:
        parts.append(f'Batches with no other active trainer: {", ".join(alone_batches[:8])}.')
    if actions:
        parts.append(f'{actions} open meeting action point(s) were theirs.')
    if given:
        parts.append(f'Open task(s) they gave others: {", ".join(given[:8])}{" …" if len(given) > 8 else ""}. The Director reviews them now.')
    if cancelled:
        parts.append('Cancelled automatically: ' + ', '.join(cancelled) + '.')
    message = ' '.join(parts)
    title = f'{emp.full_name} is no longer active'
    # The Admin's own work isn't shown to the Director (Admin matters stay private).
    is_admin = bool(emp.user_id and emp.user.role == 'admin')
    notify(leaders('admin') if is_admin else leaders('director', 'admin'), title, message, 'TASK', '/tasks', 'WARNING',
           include_actor=True)   # the person who set the status needs the hand-over list too
    givers = {t.created_by.user for t in open_tasks if t.created_by and t.created_by.user_id and t.created_by.user.role == 'manager'}
    for g in givers:
        mine = [t.task_code for t in open_tasks if t.created_by and t.created_by.user_id == g.pk]
        notify([g], title, f'Open task(s) you gave them: {", ".join(mine)}. Give them to someone else or cancel them.',
               'TASK', '/tasks', 'WARNING')
