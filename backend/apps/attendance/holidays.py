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


# ---- Telling people (23 Dec 2026 gap fixes) ----
# When a holiday changes someone's leave or work from home they get a bell alert. Several days added or
# removed together (a Christmas break) give ONE alert per request, not one per day: the view wraps the
# days in `alerts_together()`; outside it each day is sent at once.
import threading
from contextlib import contextmanager

_batch = threading.local()


@contextmanager
def alerts_together():
    outer = getattr(_batch, 'items', None) is not None
    if not outer:
        _batch.items = []
    try:
        yield
    finally:
        if not outer:
            items, _batch.items = _batch.items, None
            _send(items)


def _tell(employee, key, kind, day, name='', total=0, extra=False, start=None, end=None, added=True):
    item = dict(employee=employee, key=key, kind=kind, day=day, name=name, total=total, extra=extra,
                start=start, end=end, added=added)
    if getattr(_batch, 'items', None) is not None:
        _batch.items.append(item)
    else:
        _send([item])


def _runs(days):
    from datetime import timedelta
    days = sorted(set(days))
    runs = [[days[0], days[0]]]
    for d in days[1:]:
        if d - runs[-1][1] == timedelta(days=1):
            runs[-1][1] = d
        else:
            runs.append([d, d])
    return ', '.join(f'{a:%a %d %b}' + (f' to {b:%a %d %b}' if b != a else '') for a, b in runs)


def _send(items):
    from apps.leave.rules import fmt
    from apps.notifications.services import notify
    groups = {}
    for it in items:
        groups.setdefault((it['employee'].pk, it['key']), []).append(it)
    for rows in groups.values():
        last = rows[-1]
        days = [r['day'] for r in rows]
        many = len(set(days)) > 1
        extra = any(r['extra'] for r in rows)
        kind, total = last['kind'], fmt(float(last['total']))
        if last['added']:
            head = f"{_runs(days)} {'are now holidays' if many else 'is now a holiday'} ({last['name'] or 'holiday'})."
        else:
            head = f"{_runs(days)} {'are no longer holidays' if many else 'is no longer a holiday'}."
        link, level = '/leave', 'INFO'
        if kind == 'auto_lop':
            title, tail, link = 'Loss of Pay removed', 'The Loss of Pay for no check-in was removed.', '/attendance'
        elif kind == 'leave_cancelled':
            title = 'Leave cancelled: all days are holidays'
            tail = f"Every day of your leave ({last['start']:%d %b} to {last['end']:%d %b}) is a holiday now, so the request was cancelled."
        elif kind == 'leave_shorter':
            title = 'Your leave is shorter'
            tail = (f'Holidays do not count as leave, so your leave is now {total} day(s)'
                    + (' and the Casual Leave went back to your balance.' if extra else '.'))
        elif kind == 'leave_back':
            title, level = ('Days were added back to your leave' if many else 'A day was added back to your leave'), 'WARNING'
            tail = (f'It counts as leave again. Your leave is now {total} day(s)'
                    + (' (with Loss of Pay, because no Casual Leave was left).' if extra else '.')
                    + ' If you will work then, ask the Director or Admin to give the day(s) back.')
        elif kind == 'wfh_cancelled':
            title, link = 'Work from home cancelled: holiday', '/leave?tab=wfh'
            tail = f"Every day of your work-from-home request ({last['start']:%d %b} to {last['end']:%d %b}) is a holiday now, so it was cancelled."
        else:   # wfh_changed
            title, link = 'Work from home days changed', '/leave?tab=wfh'
            tail = f'Your work-from-home request is now {total} day(s).'
        notify([last['employee']], title, f'{head} {tail}', 'LEAVE', link, level)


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
        kind = 'auto_lop' if lv.auto_marked else 'leave_cancelled' if lv.status == 'CANCELLED' else 'leave_shorter'
        _tell(lv.employee, ('L', lv.pk), kind, day, name=holiday_name(day) or '', total=lv.total_days,
              extra=lv.status == 'APPROVED' and not was_lop and not was_comp, start=lv.start_date, end=lv.end_date)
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
            _tell(wfh.employee, ('W', wfh.pk), 'wfh_cancelled', day, name=holiday_name(day) or '',
                  start=wfh.start_date, end=wfh.end_date)
        elif n != wfh.total_days:
            more = n > wfh.total_days
            wfh.total_days = n
            wfh.save(update_fields=['total_days', 'updated_at'])
            _tell(wfh.employee, ('W', wfh.pk), 'wfh_changed', day, name=holiday_name(day) or '', total=n, added=not more)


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
        _tell(lv.employee, ('L', lv.pk), 'leave_back', day, total=lv.total_days,
              extra=iso in (lv.lop_dates or []), added=False)
    _recount_wfh(day)
