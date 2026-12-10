"""Future classes that need the Director's attention (logic-gap fixes, 2 Dec 2026):
- the trainer is on approved leave that day (full day, or the half that overlaps the class),
- the trainer is no longer active (Inactive/Resigned),
- the trainer is no longer assigned to the batch,
- the class is on a holiday,
- the class is outside the batch dates.
A class with a substitute is fine unless the substitute has the same problem."""
from datetime import time

from django.utils import timezone

OPEN = ('SCHEDULED', 'IN_PROGRESS', 'RESCHEDULED')
MIDDAY = time(13, 0)


def _midday(emp):
    """Middle of the person's own working hours (8 Dec 2026); 1 PM when unknown."""
    s, e = getattr(emp, 'work_start', None), getattr(emp, 'work_end', None)
    if not s or not e:
        return MIDDAY
    mins = ((s.hour * 60 + s.minute) + (e.hour * 60 + e.minute)) // 2
    return time(mins // 60, mins % 60)


def _leave_covers(lv, cls):
    if not lv.half_day:
        return True
    mid = _midday(lv.employee)
    if lv.half_day == 'FIRST':
        return cls.start_time < mid
    return cls.end_time > mid


def class_problems(from_date=None, limit=None):
    """List of (class, reason) for open classes from `from_date` (default today)."""
    from apps.attendance.models import Holiday
    from apps.leave.models import LeaveRequest
    from .models import ClassSchedule

    today = from_date or timezone.localdate()
    classes = list(ClassSchedule.objects.select_related('batch', 'trainer', 'substitute_trainer')
                   .prefetch_related('batch__assigned_trainers')
                   .filter(status__in=OPEN, scheduled_date__gte=today).order_by('scheduled_date', 'start_time'))
    if not classes:
        return []
    last = classes[-1].scheduled_date
    holidays = dict(Holiday.objects.filter(date__range=[today, last]).values_list('date', 'name'))
    leaves = {}
    for lv in LeaveRequest.objects.filter(status='APPROVED', end_date__gte=today, start_date__lte=last):
        revoked = set(lv.revoked_dates or [])
        leaves.setdefault(lv.employee_id, []).append((lv, revoked))

    out = []
    for c in classes:
        who = c.substitute_trainer or c.trainer
        reason = None
        if c.scheduled_date in holidays:
            reason = f'Holiday ({holidays[c.scheduled_date]})'
        elif c.scheduled_date < c.batch.start_date or c.scheduled_date > c.batch.end_date:
            reason = 'Outside the batch dates'
        elif who is None:
            reason = 'No trainer'
        elif who.employment_status != 'ACTIVE':
            reason = f'{who.full_name} is no longer active'
        elif c.substitute_trainer is None and who.id not in {t.id for t in c.batch.assigned_trainers.all()}:
            reason = f'{who.full_name} is no longer a trainer of this batch'
        else:
            for lv, revoked in leaves.get(who.id, []):
                if lv.start_date <= c.scheduled_date <= lv.end_date and c.scheduled_date.isoformat() not in revoked \
                        and _leave_covers(lv, c):
                    reason = f'{who.full_name} is on leave'
                    break
        if reason:
            out.append((c, reason))
            if limit and len(out) >= limit:
                break
    return out
