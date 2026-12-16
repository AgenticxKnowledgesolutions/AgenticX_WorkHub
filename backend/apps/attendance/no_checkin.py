"""No check-in = Loss of Pay (owner, 2 Dec 2026; changed 5 Dec 2026).

The whole working day is watched. Once the day is over (from midnight), anyone who did not check in
at any time that day and had no leave request is given one day of Loss of Pay (unpaid). Casual Leave
is NOT used. It is stored as an approved CL-type leave with all days LOP and auto_marked=True (so
payroll, holidays and revoke keep working), but it is NOT a leave request: it is hidden from the
Leave requests list (owner, 5 Dec 2026) and shown instead on the Attendance page ("No check-in ·
Loss of Pay" on that day, with "Remove LOP" for the Director/Admin) and as its own "No check-in"
column in the month-wise leave table.

Not marked: Sundays, Director/Admin, inactive staff, days before joining, days with an approved or
pending full-day leave (the pending one is decided by the Director/Admin; if it is rejected, the
day is picked up on the next run). With a half-day leave, the other half becomes LOP.

Undo: the Director/Admin presses "Remove LOP" on the Attendance page, or corrects that day to
Present / Work from home / Half day (the LOP is then removed automatically).

No scheduler: it runs on every notification-bell refresh (like meeting reminders) and via
`python manage.py mark_no_checkin` (cron shortly after midnight when hosted). Safe to run any number of times.
"""
from datetime import date, time, timedelta
from decimal import Decimal

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from apps.accounts.timefmt import ampm

# Owner, 8 Dec 2026: the rule starts on the go-live date, which the Director/Admin sets on the Attendance
# page (AppSetting 'lop_start_date'). Not set = the rule is paused. START_DATE is only a fallback (tests).
START_DATE = None
SETTING_KEY = 'lop_start_date'


def rule_start():
    """First day the no-check-in rule applies, or None while it is paused."""
    from .models import AppSetting
    raw = AppSetting.objects.filter(key=SETTING_KEY).values_list('value', flat=True).first()
    if raw:
        try:
            return date.fromisoformat(raw)
        except ValueError:
            return None
    return START_DATE
CUTOFF = time(17, 0)              # office closes
CATCH_UP_DAYS = 7                 # also look back this many days (e.g. a pending leave that was rejected)
EXEMPT_ROLES = ('director', 'admin')
REASON = 'No check-in all day and no leave request (marked automatically as Loss of Pay).'


def _days_to_check(now):
    today = now.date()
    last = today - timedelta(days=1)   # owner, 5 Dec 2026: wait until the whole day is over
    start = rule_start()
    if start is None:
        return []        # paused until the go-live date is set
    first = max(start, today - timedelta(days=CATCH_UP_DAYS))
    if last < first:
        return []
    from .holidays import working_days
    return working_days(first, last)


def mark_no_checkin(now=None, force=False):
    """Mark Loss of Pay for missed check-ins. Returns the number of days (requests) created."""
    from apps.employees.models import Employee
    from apps.leave.models import LeaveRequest, LeaveType
    from apps.notifications.services import notify
    from .models import AttendanceRecord

    now = now or timezone.localtime()
    if not force and cache.get('no_checkin_ran'):
        return 0
    cache.set('no_checkin_ran', True, 120)   # at most every 2 minutes from the bell
    flag_missed_checkouts(now)

    days = _days_to_check(now)
    if not days:
        return 0
    cl = LeaveType.objects.filter(code='CL').first()
    if cl is None:
        return 0
    staff = list(Employee.objects.filter(employment_status='ACTIVE', user__isnull=False, user__is_active=True)
                 .exclude(user__role__in=EXEMPT_ROLES))
    created = 0
    for emp in staff:
        for day in days:
            if emp.date_of_joining and emp.date_of_joining > day:
                continue
            if emp.last_working_day and day > emp.last_working_day:
                continue
            if AttendanceRecord.objects.filter(employee=emp, date=day, check_in_time__isnull=False).exists():
                continue
            leaves = LeaveRequest.objects.filter(employee=emp, status__in=['PENDING', 'APPROVED'],
                                                 start_date__lte=day, end_date__gte=day)
            halves = set()
            skip = False
            for lv in leaves:
                if day.isoformat() in (lv.revoked_dates or []):
                    continue
                if not lv.half_day:
                    skip = True
                    break
                halves.add(lv.half_day)
            if skip or halves >= {'FIRST', 'SECOND'}:
                continue
            half = ''
            if halves:
                half = 'SECOND' if 'FIRST' in halves else 'FIRST'
            with transaction.atomic():
                LeaveRequest.objects.create(
                    employee=emp, leave_type=cl, start_date=day, end_date=day, half_day=half,
                    total_days=Decimal('0.5') if half else Decimal('1'), reason=REASON, status='APPROVED',
                    review_remarks='Marked automatically', lop_dates=[day.isoformat()], auto_marked=True)
                rec, _ = AttendanceRecord.objects.get_or_create(employee=emp, date=day)
                if not rec.check_in_time:
                    rec.status = 'LEAVE' if half else 'ABSENT'
                    rec.total_hours = Decimal('0.00')
                    rec.correction_notes = (f'{rec.correction_notes}\nNo check-in: '
                                            f'{"half day " if half else ""}Loss of Pay (automatic).').strip()
                    rec.save()
            created += 1
            notify([emp.user], 'Loss of Pay: no check-in',
                   f'You did not check in on {day:%a %d %b %Y}, so {"half a day" if half else "the day"} is marked as '
                   'Loss of Pay. If you were at work, ask the Director/Admin to remove it.',
                   'ATTENDANCE', '/attendance', 'DANGER', include_actor=True)
    return created


def mark_by_hand(employee, day, user, reason):
    """Owner, 16 Dec 2026: the Director/Admin mark a no-check-in day as Loss of Pay themselves (for example a day
    the automatic rule did not cover). Same record as the automatic one (auto_marked=True), so it shows on the
    Attendance page and calendar, payroll cuts it, and "Remove LOP" undoes it. Raises ValueError with a message."""
    from apps.leave.models import LeaveRequest, LeaveType
    from apps.notifications.services import notify
    from .holidays import is_working_day
    from .models import AttendanceRecord

    today = timezone.localdate()
    if employee.user_id and employee.user.role in EXEMPT_ROLES:
        # Owner, 16 Dec 2026 (option A): check-in rules are for staff only.
        raise ValueError('The Director and Admin are not marked for no check-in.')
    if day > today:
        raise ValueError('Choose today or an earlier day.')
    if not is_working_day(day):
        raise ValueError('That day is a Sunday or a holiday, so it cannot be Loss of Pay.')
    if employee.date_of_joining and day < employee.date_of_joining:
        raise ValueError('That day is before they joined.')
    if employee.last_working_day and day > employee.last_working_day:
        raise ValueError('That day is after their last working day.')
    if AttendanceRecord.objects.filter(employee=employee, date=day, check_in_time__isnull=False).exists():
        raise ValueError('They checked in that day. Use Correct instead.')
    rec = AttendanceRecord.objects.filter(employee=employee, date=day).first()
    if rec and rec.status in ('PRESENT', 'WFH', 'HALF_DAY'):
        raise ValueError('That day is already corrected as worked. Use Correct to change it.')
    halves = set()
    for lv in LeaveRequest.objects.filter(employee=employee, status__in=['PENDING', 'APPROVED'],
                                          start_date__lte=day, end_date__gte=day):
        if day.isoformat() in (lv.revoked_dates or []):
            continue
        if lv.auto_marked:
            raise ValueError('That day is already marked as no check-in (Loss of Pay).')
        if not lv.half_day:
            raise ValueError('They have a leave request for that day. Handle it on the Leave page.')
        halves.add(lv.half_day)
    if halves >= {'FIRST', 'SECOND'}:
        raise ValueError('They have leave for the whole day.')
    cl = LeaveType.objects.filter(code='CL').first()
    if cl is None:
        raise ValueError('Casual Leave type is missing.')
    half = ('SECOND' if 'FIRST' in halves else 'FIRST') if halves else ''
    who = user.get_full_name() or user.email
    with transaction.atomic():
        req = LeaveRequest.objects.create(
            employee=employee, leave_type=cl, start_date=day, end_date=day, half_day=half,
            total_days=Decimal('0.5') if half else Decimal('1'), reason=f'No check-in (marked by {who}): {reason}',
            status='APPROVED', reviewed_by=user, review_remarks=f'Marked by {who}', lop_dates=[day.isoformat()],
            auto_marked=True)
        rec, _ = AttendanceRecord.objects.get_or_create(employee=employee, date=day)
        rec.status = 'LEAVE' if half else 'ABSENT'
        rec.total_hours = Decimal('0.00')
        rec.corrected_by = user
        rec.correction_notes = (f'{rec.correction_notes}\n[{timezone.localtime():%d %b %Y} {ampm(timezone.localtime())}] {who}: '
                                f'No check-in, {"half day " if half else ""}Loss of Pay. Reason: {reason}').strip()
        rec.save()
    if employee.user_id:
        notify([employee.user], 'Loss of Pay: no check-in',
               f'{day:%a %d %b %Y} is marked as {"half a day of " if half else ""}Loss of Pay because there was no check-in. '
               f'Reason: {reason}. If this is wrong, ask the Director/Admin to remove it.',
               'ATTENDANCE', '/attendance?tab=calendar', 'DANGER')
    return req


def flag_missed_checkouts(now=None):
    """Days before today with a check-in but no check-out: flag them once and tell the person."""
    from apps.notifications.services import notify
    from .models import AttendanceRecord
    now = now or timezone.localtime()
    today = now.date()
    n = 0
    for rec in AttendanceRecord.objects.select_related('employee__user').filter(
            date__lt=today, date__gte=max(rule_start() or today, today - timedelta(days=CATCH_UP_DAYS)),
            check_in_time__isnull=False, check_out_time__isnull=True, missed_check_out=False):
        rec.missed_check_out = True
        rec.correction_notes = f'{rec.correction_notes}\nDid not check out (hours unknown).'.strip()
        rec.save(update_fields=['missed_check_out', 'correction_notes'])
        n += 1
        if rec.employee.user_id:
            notify([rec.employee.user], 'You did not check out',
                   f'On {rec.date:%a %d %b} you checked in at {ampm(rec.check_in_time)} but did not check out, so your hours '
                   'are unknown. Ask the Director/Admin to correct it, and remember to check out before you leave.',
                   'ATTENDANCE', '/attendance', 'WARNING', include_actor=True)
    return n


def undo_for_checkin(employee, day, user):
    """Checked in after being marked: remove that day's automatic Loss of Pay. Returns True if removed."""
    from apps.leave.models import LeaveRequest
    from apps.leave.views import revoke_leave_days
    auto = LeaveRequest.objects.filter(employee=employee, status='APPROVED', auto_marked=True,
                                       start_date=day, end_date=day).first()
    if auto is None:
        return False
    with transaction.atomic():
        revoke_leave_days(auto, [day.isoformat()], user, 'Checked in that day: automatic Loss of Pay removed.')
    return True
