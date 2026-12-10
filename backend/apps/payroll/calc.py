"""Payroll arithmetic (owner, 3 Dec 2026): one day's pay = monthly salary / 30.

Unpaid days of a month (each at salary / 30, at most 30):
- Loss of Pay days from approved leave (half day = 0.5),
- attendance marked Absent (1) or Half day (0.5) on a day without approved leave,
- days before joining, and days after the last working day.
Later changes to an already finalised month (a Loss of Pay revoked, leave approved late, a holiday
added...) come back as "arrears" (paid back or cut) on the next month's salary.
"""
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

DAYS_BASIS = Decimal('30')
TWO = Decimal('0.01')
ONE = Decimal('1')
HALF = Decimal('0.5')
ARREARS_LOOKBACK_MONTHS = 6


def month_start(d):
    return date(d.year, d.month, 1)


def month_end(d):
    nxt = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return nxt - timedelta(days=1)


def next_month(d):
    return date(d.year + (d.month == 12), d.month % 12 + 1, 1)


def months_back(d, n):
    y, m = d.year, d.month - n
    while m <= 0:
        m += 12
        y -= 1
    return date(y, m, 1)


def money(x):
    """Round to whole rupees (payslips show whole rupees)."""
    return Decimal(x).quantize(ONE, rounding=ROUND_HALF_UP)


def salary_row_for(employee, month):
    """The salary structure in force for this month (newest revision on or before the month's last day)."""
    from .models import Salary
    return Salary.objects.filter(employee=employee, effective_from__lte=month_end(month)).order_by('-effective_from').first()


def salary_for(employee, month):
    """The gross fixed monthly earnings in force for this month (Loss of Pay is worked out from this)."""
    row = salary_row_for(employee, month)
    return row.monthly_salary if row else None


def hours_worked(employee, month):
    from django.db.models import Sum
    from apps.attendance.models import AttendanceRecord
    total = AttendanceRecord.objects.filter(employee=employee, date__range=[month_start(month), month_end(month)]) \
        .aggregate(h=Sum('total_hours'))['h']
    return Decimal(total or 0)


EXTRA_FIELDS = ('overtime_hours', 'overtime_rate', 'bonus', 'commission', 'holiday_pay', 'other_addition', 'other_deduction')


def lop_for(employee, month):
    """(days, dates) of Loss of Pay in this month: approved leave LOP + attendance Absent / Half day
    on days that have no approved leave. Revoked leave days are left out."""
    from apps.attendance.models import AttendanceRecord
    from apps.leave.models import LeaveRequest
    first, last = month_start(month), month_end(month)
    days, dates = Decimal('0'), []
    leave_days = set()
    for lv in LeaveRequest.objects.filter(employee=employee, status='APPROVED', start_date__lte=last, end_date__gte=first):
        revoked = set(lv.revoked_dates or [])
        d = max(lv.start_date, first)
        while d <= min(lv.end_date, last):
            if d.isoformat() not in revoked:
                leave_days.add(d)
            d += timedelta(days=1)
        w = HALF if lv.half_day else ONE
        for iso in lv.lop_dates or []:
            if iso in revoked or not (first.isoformat() <= iso <= last.isoformat()):
                continue
            days += w
            dates.append(iso + (' (half day)' if lv.half_day else ''))
    from apps.attendance.holidays import holiday_map
    holidays = holiday_map(first, last)
    for rec in AttendanceRecord.objects.filter(employee=employee, date__range=[first, last], status__in=['ABSENT', 'HALF_DAY']):
        if rec.date in leave_days:
            continue  # leave already decides that day (paid or Loss of Pay)
        if rec.date.weekday() == 6 or rec.date in holidays:
            continue  # owner, 3 Dec 2026: Sundays and holidays are always paid, never Loss of Pay
        if rec.status == 'ABSENT':
            days += ONE
            dates.append(f'{rec.date.isoformat()} (absent)')
        else:
            days += HALF
            dates.append(f'{rec.date.isoformat()} (half day worked)')
    return days, sorted(dates)


def not_joined_days(employee, month):
    """Days of the month before the joining date (unpaid)."""
    joined = getattr(employee, 'date_of_joining', None)
    if not joined or joined <= month_start(month):
        return Decimal('0')
    if joined > month_end(month):
        return DAYS_BASIS
    return min(DAYS_BASIS, Decimal(joined.day - 1))


def after_leaving_days(employee, month):
    """Days of the month after the last working day (unpaid)."""
    last_day = getattr(employee, 'last_working_day', None)
    if not last_day or last_day >= month_end(month):
        return Decimal('0')
    if last_day < month_start(month):
        return DAYS_BASIS
    return min(DAYS_BASIS, Decimal(month_end(month).day - last_day.day))


def unpaid_days(employee, month):
    """(total capped at 30, lop_days, lop_dates, not_joined, after_leaving)."""
    lop, dates = lop_for(employee, month)
    nj = not_joined_days(employee, month)
    al = after_leaving_days(employee, month)
    return min(DAYS_BASIS, lop + nj + al), lop, dates, nj, al


def arrears_for(employee, month):
    """Corrections for earlier finalised months whose unpaid days have changed since. Returns
    (amount (+ paid back / - cut), lines [(source payslip, days_before, days_now, amount)])."""
    from .models import Payslip
    total, lines = Decimal('0'), []
    for p in Payslip.objects.filter(employee=employee, run__status='FINALIZED', run__month__lt=month_start(month),
                                    run__month__gte=months_back(month, ARREARS_LOOKBACK_MONTHS)).select_related('run'):
        now = unpaid_days(employee, p.run.month)[0]
        diff = now - p.lop_settled
        if diff:
            amount = -money(p.monthly_salary / DAYS_BASIS * diff)
            lines.append((p, p.lop_settled, now, amount))
            total += amount
    return total, lines


def compute(employee, month, sal, extras=None, include_advances=True):
    """Everything on one salary slip, before saving (owner, 4 Dec 2026 layout):
    Gross pay = fixed earnings (Basic + HRA + Conveyance + Other allowances) + overtime + bonus +
                commission + holiday pay + other addition (+ arrears paid back)
    Deductions = Loss of Pay (fixed earnings / 30 x unpaid days) + PF + ESI + professional tax + TDS +
                 health insurance + other fixed deduction + other deduction (+ arrears cut) + advance
    Net pay = gross - deductions (never below 0; an advance takes only what is left)."""
    from .models import SalaryAdvance
    ex = {k: Decimal(str((extras or {}).get(k) or 0)) for k in EXTRA_FIELDS}
    salary = Decimal(sal.monthly_salary)
    per_day = (salary / DAYS_BASIS).quantize(TWO, rounding=ROUND_HALF_UP)
    unpaid, lop_days, lop_dates, nj, al = unpaid_days(employee, month)
    lop_amount = money(salary / DAYS_BASIS * unpaid)
    arrears, arrear_lines = arrears_for(employee, month)
    overtime_amount = money(ex['overtime_hours'] * ex['overtime_rate'])
    gross = salary + overtime_amount + ex['bonus'] + ex['commission'] + ex['holiday_pay'] + ex['other_addition'] \
        + max(arrears, Decimal('0'))
    fixed = {f: Decimal(getattr(sal, f) or 0) for f in sal.DEDUCTIONS}
    deductions = lop_amount + sum(fixed.values()) + ex['other_deduction'] + max(-arrears, Decimal('0'))
    before_advance = max(Decimal('0'), gross - deductions)
    advance = Decimal('0')
    plan = []
    if include_advances:
        left = before_advance
        for adv in SalaryAdvance.objects.filter(employee=employee, status='APPROVED', recover_from__lte=month_start(month)) \
                .order_by('recover_from', 'created_at'):
            take = min(adv.remaining, left)
            if take > 0:
                plan.append((adv, take))
                advance += take
                left -= take
    note = '; '.join(f'{p.run.month:%b %Y}: {"+" if a > 0 else ""}{a:,.0f} ({b:g} -> {n:g} unpaid days)'
                     for p, b, n, a in arrear_lines)
    advance = money(advance)
    return {
        'monthly_salary': salary, 'per_day': per_day, 'lop_days': lop_days, 'lop_dates': lop_dates,
        'not_joined_days': nj, 'after_leaving_days': al, 'lop_amount': lop_amount,
        'arrears_amount': arrears, 'arrears_note': note, 'arrear_lines': arrear_lines,
        'unpaid_total': unpaid, 'advance_deduction': advance,
        'basic': sal.basic, 'hra': sal.hra, 'conveyance': sal.conveyance, 'other_allowance': sal.other_allowance,
        'overtime_amount': overtime_amount, **fixed,
        'gross_pay': money(gross), 'total_deductions': money(deductions + advance),
        'hours_worked': hours_worked(employee, month),
        'net_pay': money(before_advance - advance), 'advance_plan': plan,
    }


SNAPSHOT_FIELDS = ('monthly_salary', 'per_day', 'lop_days', 'lop_dates', 'not_joined_days', 'after_leaving_days',
                   'lop_amount', 'arrears_amount', 'arrears_note', 'advance_deduction', 'basic', 'hra', 'conveyance',
                   'other_allowance', 'overtime_amount', 'pf', 'esi', 'professional_tax', 'tds', 'health_insurance',
                   'fixed_other_deduction', 'gross_pay', 'total_deductions', 'hours_worked', 'net_pay')


def extras_of(payslip):
    return {k: getattr(payslip, k) for k in EXTRA_FIELDS} if payslip else {}
