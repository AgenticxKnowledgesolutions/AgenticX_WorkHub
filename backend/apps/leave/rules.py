"""Leave rules (owner, 1 Dec 2026).

Casual Leave (CL), 12 a year:
  - 1 CL is credited each month (from the joining month in the joining year).
  - Unused CL carries forward to the next month, but no one can hold more than 3 at the start of a month.
    Example: Jan 1 unused -> Feb has 2 -> Mar has 3 -> unused 3 in Mar -> Apr still only 3 (one lapses).
  - Unused CL lapses at the end of the year.
  - A leave in a given month can only use what is available in that month.

Compensatory off (COMP):
  - Granted by the Director/Admin when someone worked on an off day (one credit = one day).
  - Must be used in the same month it was earned.

Work from home (WFH):
  - Applied for in advance or on the day. No weekly limit (owner, 16 Dec 2026; was 3 days a week).
"""
from collections import defaultdict
from datetime import date, timedelta

CL_CODE = 'CL'
COMP_CODE = 'COMP'
CL_PER_MONTH = 1
CL_MAX_HOLD = 3
WFH_MAX_PER_WEEK = None   # owner, 16 Dec 2026: no weekly limit (was 3)

MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September',
          'October', 'November', 'December']


def working_days(start, end):
    """Dates from start to end (inclusive) except Sundays and holidays."""
    from apps.attendance.holidays import working_days as wd
    return wd(start, end)


def days_text(start, end, skip=()):
    """Owner, 23 Dec 2026: the real days in words, without Sundays, holidays or given-back days.
    Days next to each other are joined: '21 Dec to 23 Dec, 26 Dec'. Falls back to the From-To range."""
    from datetime import timedelta
    days = [d for d in working_days(start, end) if d.isoformat() not in set(skip or ())]
    if not days:
        return f'{start:%d %b}' + (f' to {end:%d %b}' if end != start else '')
    runs = [[days[0], days[0]]]
    for d in days[1:]:
        if d - runs[-1][1] == timedelta(days=1):
            runs[-1][1] = d
        else:
            runs.append([d, d])
    return ', '.join(f'{a:%d %b}' + (f' to {b:%d %b}' if b != a else '') for a, b in runs)


def request_days(req, paid_only=False):
    """Working days of a leave request that still count (revoked days removed).
    paid_only: only the days that use the request's own leave type (Loss-of-Pay days and
    comp-off days inside a Casual Leave request are left out)."""
    skip = set(req.revoked_dates or [])
    if paid_only:
        skip |= set(getattr(req, 'lop_dates', None) or [])
        skip |= set(getattr(req, 'comp_dates', None) or [])
    return [d for d in working_days(req.start_date, req.end_date) if d.isoformat() not in skip]


def comp_days_in(req):
    """Comp-off days used inside a Casual Leave request (revoked days removed), as dates."""
    revoked = set(req.revoked_dates or [])
    return [date.fromisoformat(x) for x in (getattr(req, 'comp_dates', None) or []) if x not in revoked]


def lop_days(req):
    revoked = set(req.revoked_dates or [])
    return [x for x in (req.lop_dates or []) if x not in revoked]


def _usage_by_month(employee, code, year, statuses, exclude_id=None):
    from .models import LeaveRequest
    codes = [CL_CODE, COMP_CODE] if code == COMP_CODE else [code]
    qs = LeaveRequest.objects.select_related('leave_type').filter(
        employee=employee, leave_type__code__in=codes, status__in=statuses, start_date__year=year)
    if exclude_id:
        qs = qs.exclude(pk=exclude_id)
    used = defaultdict(float)
    for req in qs:
        w = day_weight(req)
        # A Casual Leave request can also use comp-off days (counted as comp-off, not CL).
        ds = request_days(req, paid_only=True) if req.leave_type.code == code else comp_days_in(req)
        for d in ds:
            used[d.month] += w
    return used


def day_weight(req):
    """How much one leave date counts: 0.5 for a half-day leave, else 1."""
    return 0.5 if getattr(req, 'half_day', '') else 1


def fmt(n):
    """2.0 -> '2', 1.5 -> '1.5'."""
    return f'{n:g}'


def cl_plan(employee, year, statuses=('APPROVED', 'PENDING'), exclude_id=None, extra_days=None, weight=1):
    """Month-by-month Casual Leave for one person and year.
    extra_days: dates of a new request to test. Returns (months, problem) where months is a list of
    dicts (month, available, used, remaining) and problem is a message if any month goes below zero."""
    used = _usage_by_month(employee, CL_CODE, year, statuses, exclude_id)
    for d in extra_days or []:
        used[d.month] += weight
    start_month = 1
    joined = getattr(employee, 'date_of_joining', None)
    if joined and joined.year == year:
        start_month = joined.month
    elif joined and joined.year > year:
        start_month = 13
    months, carry, problem = [], 0, None
    for m in range(1, 13):
        available = min(carry + CL_PER_MONTH, CL_MAX_HOLD) if m >= start_month else 0
        u = used.get(m, 0)
        remaining = available - u
        if remaining < 0 and problem is None:
            problem = (f'Not enough Casual Leave in {MONTHS[m - 1]} {year}: {fmt(available)} available '
                       f'(1 for the month + up to {CL_MAX_HOLD - 1} carried forward), {fmt(u)} needed.')
        months.append({'month': m, 'name': MONTHS[m - 1], 'available': available, 'used': u,
                       'remaining': max(remaining, 0)})
        carry = max(remaining, 0)
    return months, problem


def comp_plan(employee, year, statuses=('APPROVED', 'PENDING'), exclude_id=None, extra_days=None, weight=1):
    """Compensatory off per month: earned (credits) vs used. Same-month use only."""
    from .models import CompOffCredit
    earned = defaultdict(int)
    for c in CompOffCredit.objects.filter(employee=employee, earned_on__year=year):
        earned[c.earned_on.month] += 1
    used = _usage_by_month(employee, COMP_CODE, year, statuses, exclude_id)
    for d in extra_days or []:
        used[d.month] += weight
    months, problem = [], None
    for m in range(1, 13):
        e, u = earned.get(m, 0), used.get(m, 0)
        if u > e and problem is None:
            problem = (f'Not enough Compensatory Off in {MONTHS[m - 1]} {year}: {fmt(e)} earned, {fmt(u)} needed. '
                       'A comp-off must be used in the month it was earned.')
        months.append({'month': m, 'name': MONTHS[m - 1], 'earned': e, 'used': u, 'remaining': max(e - u, 0)})
    return months, problem


def active_dates(lv):
    """The dates a leave request still covers: its dates minus any revoked (given back) days."""
    revoked = set(lv.revoked_dates or [])
    out, d = set(), lv.start_date
    while d <= lv.end_date:
        if d.isoformat() not in revoked:
            out.add(d)
        d += timedelta(days=1)
    return out


WFH_NOTICE_MINUTES = 30   # owner, 18 Dec 2026: WFH for today must be applied 30 min before the start time


def wfh_today_deadline(employee):
    """Latest time WFH for today can be applied: the person's start time minus 30 minutes."""
    from datetime import datetime, time
    start = getattr(employee, 'work_start', None) or time(9, 30)
    return (datetime.combine(date.today(), start) - timedelta(minutes=WFH_NOTICE_MINUTES)).time()


def week_of(d):
    monday = d - timedelta(days=d.weekday())
    return monday, monday + timedelta(days=6)


def wfh_problem(employee, days, exclude_id=None):
    """Message if adding these WFH days would go over WFH_MAX_PER_WEEK working days in any week.
    No limit (None) since 16 Dec 2026."""
    if not WFH_MAX_PER_WEEK:
        return None
    from .models import WFHRequest
    weeks = defaultdict(list)
    for d in days:
        weeks[week_of(d)].append(d)
    for (mon, sun), new_days in sorted(weeks.items()):
        qs = WFHRequest.objects.filter(employee=employee, status__in=['PENDING', 'APPROVED'],
                                       start_date__lte=sun, end_date__gte=mon)
        if exclude_id:
            qs = qs.exclude(pk=exclude_id)
        taken = set()
        for r in qs:
            taken.update(d for d in working_days(r.start_date, r.end_date) if mon <= d <= sun)
        total = len(taken | set(new_days))
        if total > WFH_MAX_PER_WEEK:
            return (f'Work from home is limited to {WFH_MAX_PER_WEEK} days a week. The week of '
                    f'{mon:%d %b} to {sun:%d %b} would have {total} WFH days.')
    return None


def wfh_days_this_week(employee, today):
    from .models import WFHRequest
    mon, sun = week_of(today)
    taken = set()
    for r in WFHRequest.objects.filter(employee=employee, status__in=['PENDING', 'APPROVED'],
                                       start_date__lte=sun, end_date__gte=mon):
        taken.update(d for d in working_days(r.start_date, r.end_date) if mon <= d <= sun)
    return len(taken)


def month_end(d):
    nxt = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return nxt - timedelta(days=1)


def split_leave(employee, year, days, statuses=('APPROVED', 'PENDING'), exclude_id=None, weight=1):
    """Split requested days into Casual Leave, Compensatory Off and Loss of Pay (owner, 2 Dec 2026):
    earliest days use CL while the month still has it, then comp-off earned in that month,
    and the rest become LOP (unpaid). Returns (cl, comp, lop) lists of dates."""
    cl, comp, lop = [], [], []
    for d in sorted(days):
        if not cl_plan(employee, year, statuses=statuses, exclude_id=exclude_id, extra_days=cl + [d], weight=weight)[1]:
            cl.append(d)
        elif not comp_plan(employee, year, statuses=statuses, exclude_id=exclude_id, extra_days=comp + [d], weight=weight)[1]:
            comp.append(d)
        else:
            lop.append(d)
    return cl, comp, lop


def split_cl(employee, year, days, statuses=('APPROVED', 'PENDING'), exclude_id=None, weight=1):
    """(paid, lop) where paid = CL + comp-off days."""
    cl, comp, lop = split_leave(employee, year, days, statuses, exclude_id, weight)
    return sorted(cl + comp), lop


def leave_by_month(employee, year):
    """Month-wise leave for one person (owner, 2 Dec 2026): approved days split into CL, comp-off
    and LOP, plus days still waiting for approval. Half days count 0.5; revoked days are left out."""
    from .models import LeaveRequest
    rows = {m: {'month': m, 'name': MONTHS[m - 1], 'cl': 0.0, 'comp': 0.0, 'lop': 0.0, 'no_checkin': 0.0, 'other': 0.0,
                'lop_dates': [],
                'total': 0.0, 'pending': 0.0} for m in range(1, 13)}
    qs = LeaveRequest.objects.select_related('leave_type').filter(
        employee=employee, status__in=('APPROVED', 'PENDING'), start_date__year=year)
    for req in qs:
        w = day_weight(req)
        lop_set = set(req.lop_dates or [])
        comp_set = set(getattr(req, 'comp_dates', None) or [])
        code = req.leave_type.code
        for d in request_days(req):
            row = rows[d.month]
            if req.status == 'PENDING':
                row['pending'] += w
                continue
            iso = d.isoformat()
            if req.auto_marked:
                key = 'no_checkin'          # Loss of Pay because there was no check-in all day
                row['lop_dates'].append({'date': iso, 'why': 'no check-in', 'half': bool(req.half_day)})
            elif iso in lop_set:
                key = 'lop'
                row['lop_dates'].append({'date': iso, 'why': 'leave beyond balance', 'half': bool(req.half_day)})
            elif iso in comp_set or code == COMP_CODE:
                key = 'comp'
            elif code == CL_CODE:
                key = 'cl'
            else:
                key = 'other'
            row[key] += w
            row['total'] += w
    for m in rows.values():
        m['lop_dates'].sort(key=lambda x: x['date'])
    return [rows[m] for m in range(1, 13)]
