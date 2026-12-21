"""Working days (owner rule): Sunday is the weekly off, plus public holidays and company leave days
(Holiday model, set by the Director/Admin). Used by leave, WFH, attendance, daily reports and classes."""
from datetime import timedelta


def holiday_map(start, end):
    """{date: name} of holidays between start and end (inclusive)."""
    from .models import Holiday
    return dict(Holiday.objects.filter(date__range=[start, end]).values_list('date', 'name'))


def holiday_name(day):
    from .models import Holiday
    return Holiday.objects.filter(date=day).values_list('name', flat=True).first()


def is_working_day(day):
    return day.weekday() != 6 and holiday_name(day) is None


def working_days(start, end):
    """Dates from start to end (inclusive) except Sundays and holidays."""
    if end < start:
        return []
    off = holiday_map(start, end)
    out, d = [], start
    while d <= end:
        if d.weekday() != 6 and d not in off:
            out.append(d)
        d += timedelta(days=1)
    return out


# ---------- keep leave in step when a holiday is added or removed (logic-gap fix, 2 Dec 2026) ----------
def _covering(day):
    from apps.leave.models import LeaveRequest
    return LeaveRequest.objects.select_for_update().select_related('leave_type', 'employee').filter(
        status__in=['PENDING', 'APPROVED'], start_date__lte=day, end_date__gte=day)


def holiday_added(day, user):
    """A day inside a leave became a holiday: it no longer counts as leave, Loss of Pay or comp-off.
    Approved Casual Leave goes back to the balance; Loss of Pay marked for no check-in is cancelled."""
    from decimal import Decimal
    from apps.leave import rules
    from apps.leave.views import get_balance, rebalance_lop
    from .models import AttendanceRecord
    iso = day.isoformat()
    touched = set()
    for lv in _covering(day):
        if iso in (lv.revoked_dates or []):
            continue
        w = Decimal(str(rules.day_weight(lv)))
        was_lop, was_comp = iso in (lv.lop_dates or []), iso in (lv.comp_dates or [])
        if lv.auto_marked:
            lv.status = 'CANCELLED'
            lv.review_remarks = 'Removed: the day was declared a holiday.'
        else:
            lv.total_days = max(Decimal('0'), lv.total_days - w)
            lv.lop_dates = [x for x in (lv.lop_dates or []) if x != iso]
            lv.comp_dates = [x for x in (lv.comp_dates or []) if x != iso]
            if lv.status == 'APPROVED' and not was_lop and not was_comp:
                bal = get_balance(lv.employee, lv.leave_type, lv.start_date.year)
                if bal is not None:
                    bal.used_days = max(Decimal('0'), bal.used_days - w)
                    bal.save()
            if not rules.working_days(lv.start_date, lv.end_date):
                lv.status = 'CANCELLED'
                lv.review_remarks = (lv.review_remarks + ' ' if lv.review_remarks else '') + 'All days are holidays now.'
        lv.save()
        touched.add((lv.employee_id, lv.start_date.year, lv.employee))
        AttendanceRecord.objects.filter(employee=lv.employee, date=day, check_in_time__isnull=True,
                                        status__in=['ABSENT', 'LEAVE']).delete()
    for _, year, emp in touched:
        rebalance_lop(emp, year)
    _recount_wfh(day)


def _recount_wfh(day):
    """Work from home counts only working days (owner, 21 Dec 2026: "fix all gap"): when a holiday is
    added or removed inside a WFH request, its day count follows. All days holidays -> cancelled."""
    from apps.leave.models import WFHRequest
    for wfh in WFHRequest.objects.select_for_update().filter(status__in=['PENDING', 'APPROVED'],
                                                             start_date__lte=day, end_date__gte=day):
        n = len(working_days(wfh.start_date, wfh.end_date))
        if n == 0:
            wfh.status = 'CANCELLED'
            wfh.review_remarks = (wfh.review_remarks + ' ' if wfh.review_remarks else '') + 'All days are holidays now.'
            wfh.save(update_fields=['status', 'review_remarks', 'updated_at'])
        elif n != wfh.total_days:
            wfh.total_days = n
            wfh.save(update_fields=['total_days', 'updated_at'])


def holiday_removed(day, user):
    """A holiday inside a leave became a working day again: it counts as leave again. For approved
    Casual Leave it uses CL if the month has it, otherwise it becomes Loss of Pay."""
    from decimal import Decimal
    from apps.leave import rules
    from apps.leave.views import get_balance
    from .models import AttendanceRecord
    iso = day.isoformat()
    for lv in _covering(day):
        if iso in (lv.revoked_dates or []) or lv.auto_marked:
            continue
        w = Decimal(str(rules.day_weight(lv)))
        lv.total_days = lv.total_days + w
        if lv.status == 'APPROVED':
            if lv.leave_type.code == rules.CL_CODE:
                _, problem = rules.cl_plan(lv.employee, day.year, statuses=('APPROVED',), extra_days=[], weight=1)
                if problem:
                    lv.lop_dates = sorted(set(lv.lop_dates or []) | {iso})
                else:
                    bal = get_balance(lv.employee, lv.leave_type, lv.start_date.year)
                    if bal is not None:
                        bal.used_days += w
                        bal.save()
            if not lv.half_day:
                AttendanceRecord.objects.update_or_create(employee=lv.employee, date=day,
                                                          defaults={'status': 'LEAVE', 'total_hours': Decimal('0.00')})
        lv.save()
    _recount_wfh(day)
