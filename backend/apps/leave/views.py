from rest_framework import viewsets, permissions
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError, PermissionDenied
from rest_framework.response import Response
from rest_framework.pagination import PageNumberPagination
from django.db import transaction, models
from django.utils import timezone
from datetime import timedelta
from decimal import Decimal
from .models import LeaveType, LeaveBalance, LeaveRequest, CompOffCredit, WFHRequest
from .serializers import (LeaveTypeSerializer, LeaveBalanceSerializer, LeaveRequestSerializer,
                          CompOffCreditSerializer, WFHRequestSerializer)
from . import rules
from apps.accounts.timefmt import ampm
from apps.training.models import ClassSchedule
from apps.attendance.models import AttendanceRecord
from apps.accounts.permissions import (
    is_director_or_admin, get_employee, IsDirectorOrAdmin, ReadAnyWriteDirectorOrAdmin, hide_admin_attendance,
)



def _holiday_check(request, start, end, days, what):
    """Owner, 23 Dec 2026: when the chosen dates include holidays, say so; the request is only for the
    working days. Asked once (400 code holidays_in_range); the page resends with holidays_ok: true.
    Only holidays chosen -> code only_holidays."""
    from apps.attendance.holidays import holiday_map
    hols = sorted(holiday_map(start, end).items())
    if not hols:
        return
    hol_txt = ', '.join(f'{d:%a %d %b} ({name})' for d, name in hols)
    verb = 'is a holiday' if len(hols) == 1 else 'are holidays'
    if not days:
        raise ValidationError({'detail': f'{hol_txt} {verb}, so no {what} is needed. Choose working days only.',
                               'code': 'only_holidays'})
    if str(request.data.get('holidays_ok', '')).lower() in ('true', '1', 'yes'):
        return
    n = len(days)
    raise ValidationError({
        'detail': f'{hol_txt} {verb} already. {what[0].upper() + what[1:]} is applied only for the working days: '
                  f'{", ".join(f"{d:%a %d %b}" for d in days)} ({n} day{"" if n == 1 else "s"}).',
        'code': 'holidays_in_range', 'days': [d.isoformat() for d in days]})

def working_days(start, end):
    """Dates from start to end (inclusive) that are working days. Sunday is the weekly off.
    Public holidays / company leave days are added when the Holidays module is built."""
    from apps.attendance.holidays import working_days as wd
    return wd(start, end)


def get_balance(employee, leave_type, year):
    return LeaveBalance.objects.filter(employee=employee, leave_type=leave_type, year=year).first()


def leave_days_left(leave_req):
    """Working days of an approved leave that are still leave (not revoked)."""
    revoked = set(leave_req.revoked_dates or [])
    return [d for d in working_days(leave_req.start_date, leave_req.end_date) if d.isoformat() not in revoked]


def rebalance_lop(employee, year):
    """Owner, 2 Dec 2026: when Casual Leave or comp-off is freed (a leave cancelled, rejected or
    revoked, or a comp-off granted), leave that was marked Loss of Pay is switched back to Casual
    Leave / comp-off as far as the balance allows. Applies to pending requests and approved ones
    that haven't started yet, oldest dates first. Returns the number of days changed from LOP."""
    from django.utils import timezone as tz
    today = tz.localdate()
    changed = 0
    reqs = (LeaveRequest.objects.select_for_update()
            .filter(employee=employee, leave_type__code=rules.CL_CODE, start_date__year=year)
            .exclude(lop_dates=[])
            .filter(models.Q(status='PENDING') | models.Q(status='APPROVED', start_date__gte=today))
            .order_by('start_date', 'created_at'))
    for req in reqs:
        weight = rules.day_weight(req)
        revoked = set(req.revoked_dates or [])
        days = [d for d in working_days(req.start_date, req.end_date) if d.isoformat() not in revoked]
        cl, comp, lop = rules.split_leave(employee, year, days, exclude_id=req.pk, weight=weight)
        new_lop = [d.isoformat() for d in lop]
        old_lop = [x for x in (req.lop_dates or []) if x not in revoked]
        if len(new_lop) >= len(old_lop):
            continue
        back = len(old_lop) - len(new_lop)
        old_comp = [x for x in (req.comp_dates or []) if x not in revoked]
        old_cl = len(days) - len(old_lop) - len(old_comp)
        req.lop_dates = new_lop
        req.comp_dates = [d.isoformat() for d in comp]
        req.save(update_fields=['lop_dates', 'comp_dates', 'updated_at'])
        changed += back
        if req.status == 'APPROVED' and len(cl) != old_cl:
            balance = get_balance(employee, req.leave_type, req.start_date.year)
            if balance is not None:
                balance.used_days = max(Decimal('0'), balance.used_days + Decimal(len(cl) - old_cl) * Decimal(str(weight)))
                balance.save()
        from apps.notifications.services import notify
        amount = rules.fmt(back * weight)
        notify([employee], 'Loss of Pay changed to paid leave',
               f'{amount} day(s) of your leave from {req.start_date:%d %b} are no longer Loss of Pay, because '
               f'Casual Leave or comp-off became available. Now: {describe_split(req)}.',
               'LEAVE', '/leave', 'SUCCESS', include_actor=True)
    return changed


def describe_split(req):
    """'2 CL + 1 Comp-off + 1 LOP' for a leave request (revoked days left out)."""
    w = rules.day_weight(req)
    revoked = set(req.revoked_dates or [])
    days = [d.isoformat() for d in working_days(req.start_date, req.end_date) if d.isoformat() not in revoked]
    lop = len([x for x in days if x in set(req.lop_dates or [])])
    comp = len([x for x in days if x in set(req.comp_dates or [])])
    main = len(days) - lop - comp
    parts = []
    if main:
        parts.append(f'{rules.fmt(main * w)} {req.leave_type.code}')
    if comp:
        parts.append(f'{rules.fmt(comp * w)} Comp-off')
    if lop:
        parts.append(f'{rules.fmt(lop * w)} LOP')
    return ' + '.join(parts) or '0'


def revoke_leave_days(leave_req, dates, user, reason):
    """Take the given dates off an APPROVED leave because the person came to work.
    Returns the number of days given back to the balance. Call inside a transaction."""
    from django.utils import timezone as tz
    still = {d.isoformat(): d for d in leave_days_left(leave_req)}
    picked = sorted({str(d) for d in dates} & set(still))
    if not picked:
        raise ValidationError({'detail': 'Choose at least one leave day that has not been revoked yet.'})
    w = Decimal(str(rules.day_weight(leave_req)))
    n = Decimal(len(picked)) * w
    not_balance = set(leave_req.lop_dates or []) | set(leave_req.comp_dates or [])  # LOP/comp-off don't use the balance
    n_paid = Decimal(len([x for x in picked if x not in not_balance])) * w

    balance = get_balance(leave_req.employee, leave_req.leave_type, leave_req.start_date.year)
    if balance is not None and n_paid:
        balance.used_days = max(Decimal('0'), balance.used_days - n_paid)
        balance.save()

    who = (user.get_full_name() or user.email) if user else 'System'
    stamp = f"{tz.localtime():%d %b %Y} {ampm(tz.localtime())}"
    for iso in picked:
        day = still[iso]
        rec = AttendanceRecord.objects.filter(employee=leave_req.employee, date=day).first()
        if rec is None or rec.check_in_time:
            continue  # already checked in (counted as working) or nothing recorded
        if day >= tz.localdate():
            rec.delete()  # today / future: they will check in normally
        else:
            rec.status = 'PRESENT'
            rec.correction_notes = f'{rec.correction_notes}\n[{stamp}] {who}: LEAVE -> PRESENT. Leave revoked: {reason}'.strip()
            rec.corrected_by = user
            rec.save()

    leave_req.revoked_dates = sorted(set(leave_req.revoked_dates or []) | set(picked))
    leave_req.revoked_days = leave_req.revoked_days + n
    leave_req.total_days = max(Decimal('0'), leave_req.total_days - n)
    leave_req.revoke_notes = f'{leave_req.revoke_notes}\n[{stamp}] {who}: {len(picked)} day(s) revoked ({", ".join(picked)}). {reason}'.strip()
    if not leave_days_left(leave_req):
        leave_req.status = 'REVOKED'
    leave_req.save()
    if leave_req.leave_type.code in (rules.CL_CODE, rules.COMP_CODE):
        rebalance_lop(leave_req.employee, leave_req.start_date.year)
    return len(picked)


def approve_leave(leave_req, user, remarks):
    """Approve a leave request: checks the CL / comp-off plan or balance, updates the balance and marks
    attendance as LEAVE. Raises ValidationError when the days are no longer available. Call inside a
    transaction. Used by the Director/Admin approval and for the Admin's own leave (no approval, 9 Dec 2026)."""
    days = working_days(leave_req.start_date, leave_req.end_date)
    weight = rules.day_weight(leave_req)
    total = Decimal(len(days)) * Decimal(str(weight))
    code = leave_req.leave_type.code
    balance = get_balance(leave_req.employee, leave_req.leave_type, leave_req.start_date.year)
    lop_set = set(leave_req.lop_dates or [])
    comp_set = set(leave_req.comp_dates or [])
    paid_days = [d for d in days if d.isoformat() not in lop_set and d.isoformat() not in comp_set]
    comp_days = [d for d in days if d.isoformat() in comp_set]
    if code in (rules.CL_CODE, rules.COMP_CODE):
        plan = rules.cl_plan if code == rules.CL_CODE else rules.comp_plan
        _, problem = plan(leave_req.employee, leave_req.start_date.year, statuses=('APPROVED',),
                          exclude_id=leave_req.pk, extra_days=paid_days, weight=weight)
        if not problem and comp_days:
            _, problem = rules.comp_plan(leave_req.employee, leave_req.start_date.year, statuses=('APPROVED',),
                                         exclude_id=leave_req.pk, extra_days=comp_days, weight=weight)
        if problem:
            raise ValidationError({'detail': f'{leave_req.employee.full_name}: {problem}'})
    elif balance is None or Decimal(str(balance.remaining_days)) < total:
        left = balance.remaining_days if balance else 0
        raise ValidationError({'detail': f'Employee does not have enough leave balance ({left} day(s) left, {total} needed).'})

    if balance is not None:  # kept as a simple year total for reports (paid days only)
        balance.used_days += Decimal(len(paid_days)) * Decimal(str(weight))
        balance.save()

    for day in ([] if leave_req.half_day else days):  # half day: they still check in for the other half
        AttendanceRecord.objects.update_or_create(
            employee=leave_req.employee, date=day,
            defaults={'status': 'LEAVE', 'total_hours': Decimal('0.00')},
        )

    leave_req.status = 'APPROVED'
    leave_req.total_days = total
    leave_req.reviewed_by = user
    leave_req.review_remarks = remarks
    leave_req.save()


def _is_director(employee):
    """Owner, 9 Dec 2026: the Director asks the Admin for leave / work from home."""
    return bool(employee and employee.user_id and employee.user.role == 'director')


def notify_substitutes(leave_req):
    """Logic-gap fix (2 Dec 2026): a trainer's classes during the leave need a substitute."""
    from apps.training.checks import class_problems
    mine = [c for c, r in class_problems(from_date=leave_req.start_date)
            if c.scheduled_date <= leave_req.end_date and (c.substitute_trainer or c.trainer).id == leave_req.employee_id
            and r.endswith('is on leave')]
    if mine:
        from apps.notifications.services import notify, leaders, CLASSES_LINK
        notify(leaders('director', 'admin'), f'Substitute needed: {leave_req.employee.full_name}',
               f'{len(mine)} class(es) between {leave_req.start_date:%d %b} and {leave_req.end_date:%d %b} have '
               f'{leave_req.employee.full_name} as trainer. Assign a substitute or move them.',
               'CLASS', CLASSES_LINK, 'WARNING', include_actor=True)


class LeaveTypeViewSet(viewsets.ModelViewSet):
    serializer_class = LeaveTypeSerializer
    permission_classes = [ReadAnyWriteDirectorOrAdmin]

    def get_queryset(self):
        qs = LeaveType.objects.all().order_by('name')
        # Only types that can be applied for, unless ?all=1 (old records may use switched-off types).
        return qs if self.request.query_params.get('all') else qs.filter(is_active=True)


class LeaveBalanceViewSet(viewsets.ModelViewSet):
    """Everyone sees their own balance; Director/Admin see and adjust everyone's."""
    serializer_class = LeaveBalanceSerializer
    permission_classes = [ReadAnyWriteDirectorOrAdmin]

    def get_queryset(self):
        user = self.request.user
        qs = hide_admin_attendance(user, LeaveBalance.objects.select_related('employee', 'leave_type').all())
        if not is_director_or_admin(user):
            employee = get_employee(user)
            if employee is None:
                return qs.none()
            qs = qs.filter(employee=employee)
        if self.request.query_params.get('mine'):
            qs = qs.filter(employee=get_employee(user))
        emp_param = self.request.query_params.get('employee')
        if emp_param:
            qs = qs.filter(employee_id=emp_param)
        year_param = self.request.query_params.get('year')
        if year_param:
            qs = qs.filter(year=year_param)
        return qs.order_by('-year', 'employee__full_name', 'leave_type__name')

    def _no_own(self, employee):
        # Owner, 9 Dec 2026: the Director's own balance is changed only by the Admin.
        user = self.request.user
        if not user.is_superuser and user.role == 'director' and employee and employee.user_id == user.id:
            raise PermissionDenied('Your own leave balance is changed by the Admin.')

    def perform_create(self, serializer):
        self._no_own(serializer.validated_data.get('employee'))
        serializer.save()

    def perform_update(self, serializer):
        self._no_own(serializer.instance.employee)
        serializer.save()

    def perform_destroy(self, instance):
        self._no_own(instance.employee)
        instance.delete()


class LeavePagination(PageNumberPagination):
    """?page_size= up to 1000 (the LMS month view loads all approved leave at once)."""
    page_size = 50
    page_size_query_param = 'page_size'
    max_page_size = 1000


class LeaveRequestViewSet(viewsets.ModelViewSet):
    """
    Everyone: apply for their own leave, see their own requests, cancel their own pending request.
    Director/Admin: see all requests, approve or reject (never their own).
    Requests cannot be edited. Director/Admin may delete one permanently (owner, 9 Dec 2026).
    """
    serializer_class = LeaveRequestSerializer
    permission_classes = [permissions.IsAuthenticated]
    pagination_class = LeavePagination
    http_method_names = ['get', 'post', 'delete', 'head', 'options']

    def get_queryset(self):
        user = self.request.user
        # Owner, 9 Dec 2026: the Admin's leave is the Admin's own business; the Director doesn't see it.
        qs = hide_admin_attendance(user, LeaveRequest.objects.select_related('employee', 'leave_type', 'reviewed_by').all())
        if not is_director_or_admin(user):
            employee = get_employee(user)
            if employee is None:
                return qs.none()
            qs = qs.filter(employee=employee)
        if self.action == 'list':
            # Owner, 5 Dec 2026: "no check-in" Loss of Pay is not a leave request; it is shown on the
            # Attendance page instead. (Still reachable by id, so it can be removed/revoked.)
            qs = qs.exclude(auto_marked=True)

        status_param = self.request.query_params.get('status')
        emp_param = self.request.query_params.get('employee')
        if status_param:
            qs = qs.filter(status=status_param)
        if emp_param:
            qs = qs.filter(employee_id=emp_param)
        return qs.order_by('-created_at')

    def perform_create(self, serializer):
        employee = get_employee(self.request.user)
        if employee is None:
            raise ValidationError({'detail': 'Your login is not linked to an employee profile. Contact Admin.'})

        data = serializer.validated_data
        start, end, leave_type = data['start_date'], data['end_date'], data['leave_type']
        if not (data.get('reason') or '').strip():
            raise ValidationError({'detail': 'Please give a reason for the leave.'})
        if start < timezone.localdate():
            # Owner rule (28 Nov 2026): leave can't be applied for past dates.
            raise ValidationError({'detail': 'Leave cannot be applied for a past date. Choose today or a later date.'})
        if end < start:
            raise ValidationError({'detail': '"To date" cannot be before "From date".'})
        if (start == timezone.localdate() and not data.get('half_day')
                and AttendanceRecord.objects.filter(employee=employee, date=start, check_in_time__isnull=False).exists()):
            # Owner, 18 Dec 2026: someone who checked in today is working today; only a half day can be taken.
            raise ValidationError({'detail': 'You have already checked in today, so a full-day leave cannot start today. '
                                             'Apply for a half day (afternoon) for today, or start the leave tomorrow.'})
        if start.year != end.year:
            raise ValidationError({'detail': 'A leave request cannot cross into the next year. Please apply separately.'})

        half = data.get('half_day') or ''
        if half and start != end:
            raise ValidationError({'detail': 'A half-day leave is for one date only. Choose the same From and To date.'})
        days = working_days(start, end)
        if not days:
            _holiday_check(self.request, start, end, days, 'leave')
            raise ValidationError({'detail': 'The selected dates have no working days (Sunday and holidays are off).'})
        weight = 0.5 if half else 1
        total = Decimal(len(days)) * Decimal(str(weight))

        overlapping = LeaveRequest.objects.filter(
            employee=employee, status__in=['PENDING', 'APPROVED'],
            start_date__lte=end, end_date__gte=start,
        )
        # The other half of the same day is allowed (morning + afternoon).
        if half:
            overlapping = overlapping.exclude(half_day__in=[h for h in ('FIRST', 'SECOND') if h != half])
        # Owner, 18 Dec 2026: revoked (given back) days are free again and can be applied for.
        if any(rules.active_dates(lv) & set(days) for lv in overlapping):
            raise ValidationError({'detail': 'You already have a pending or approved leave on some of these dates.'})
        # Owner, 21 Dec 2026: the same rule both ways; work from home already refuses leave days.
        wfh_clash = WFHRequest.objects.filter(employee=employee, status__in=['PENDING', 'APPROVED'],
                                              start_date__lte=end, end_date__gte=start).order_by('start_date').first()
        if wfh_clash:
            when = f'{wfh_clash.start_date:%d %b}' + (f' to {wfh_clash.end_date:%d %b}' if wfh_clash.end_date != wfh_clash.start_date else '')
            raise ValidationError({'detail': f'You have a work-from-home request for {when}. Cancel it first on the Leave page '
                                             '(Work from home tab), then apply for leave.', 'code': 'wfh_on_leave_days'})

        if not leave_type.is_active:
            raise ValidationError({'detail': f'{leave_type.name} can no longer be applied for.'})
        _holiday_check(self.request, start, end, days, 'leave')   # 23 Dec 2026: after the other checks
        lop, comp = [], []
        if leave_type.code == rules.CL_CODE:
            _, problem = rules.cl_plan(employee, start.year, extra_days=days, weight=weight)
            if problem:
                # Owner, 2 Dec 2026: not enough CL -> use comp-off earned in that month next, then LOP.
                cl, comp, lop = rules.split_leave(employee, start.year, days, weight=weight)
                allow_lop = str(self.request.data.get('allow_lop', '')).lower() in ('true', '1', 'yes')
                if not allow_lop:
                    parts = [f'{rules.fmt(len(cl) * weight)} day(s) Casual Leave']
                    if comp:
                        parts.append(f'{rules.fmt(len(comp) * weight)} day(s) Compensatory Off')
                    if lop:
                        parts.append(f'{rules.fmt(len(lop) * weight)} day(s) Loss of Pay (LOP, unpaid)')
                    raise ValidationError({
                        'detail': f'{problem} You can still apply as: ' + ' + '.join(parts) + '.',
                        'code': 'cl_insufficient', 'paid_days': len(cl) * weight,
                        'comp_days': len(comp) * weight, 'lop_days': len(lop) * weight})
        elif leave_type.code == rules.COMP_CODE:
            _, problem = rules.comp_plan(employee, start.year, extra_days=days, weight=weight)
            if problem:
                raise ValidationError({'detail': problem + ' Tip: apply as Casual Leave instead; when Casual Leave runs out, '
                                                 'your comp-off is used automatically and only the rest is Loss of Pay.'})
        else:
            balance = get_balance(employee, leave_type, start.year)
            if balance is None:
                raise ValidationError({'detail': f'You have no {leave_type.name} balance for {start.year}. Contact Admin.'})
            if Decimal(str(balance.remaining_days)) < total:
                raise ValidationError({'detail': f'Not enough {leave_type.name}: {balance.remaining_days} day(s) left, {total} requested.'})

        affected = ClassSchedule.objects.filter(
            trainer=employee, scheduled_date__range=[start, end], status='SCHEDULED',
        ).count()
        if self.request.user.role == 'admin':
            # Owner, 9 Dec 2026: the Admin doesn't ask anyone for leave; it is recorded as approved at once.
            with transaction.atomic():
                leave_req = serializer.save(employee=employee, total_days=total, status='APPROVED',
                                            lop_dates=[d.isoformat() for d in lop], comp_dates=[d.isoformat() for d in comp],
                                            reviewed_by=self.request.user, review_remarks='Recorded by the Admin',
                                            affected_classes_count=affected)
                approve_leave(leave_req, self.request.user, 'Recorded by the Admin (no approval needed)')
            return
        serializer.save(employee=employee, total_days=total, status='PENDING', lop_dates=[d.isoformat() for d in lop],
                        comp_dates=[d.isoformat() for d in comp],
                        reviewed_by=None, review_remarks='', affected_classes_count=affected)

    def _check_reviewable(self, request, leave_req):
        if leave_req.status != 'PENDING':
            raise ValidationError({'detail': f'This request is already {leave_req.get_status_display().lower()}.'})
        if leave_req.employee_id and leave_req.employee == get_employee(request.user):
            raise PermissionDenied('You cannot approve or reject your own leave.')
        if _is_director(leave_req.employee) and request.user.role != 'admin':
            raise PermissionDenied("Only the Admin approves the Director's leave.")

    @action(detail=True, methods=['post'], url_path='approve', permission_classes=[IsDirectorOrAdmin])
    def approve(self, request, pk=None):
        with transaction.atomic():
            leave_req = LeaveRequest.objects.select_for_update().get(pk=self.get_object().pk)
            self._check_reviewable(request, leave_req)
            if leave_req.employee.employment_status != 'ACTIVE':   # 22 Dec 2026 gap fix
                raise ValidationError({'detail': f'{leave_req.employee.full_name} is no longer active, so this leave cannot be approved.'})
            approve_leave(leave_req, request.user, (request.data.get('remarks') or '').strip() or 'Approved')

        # Logic-gap fix (2 Dec 2026): a trainer's classes during the leave need a substitute.
        notify_substitutes(leave_req)
        return Response(LeaveRequestSerializer(leave_req).data)

    @action(detail=True, methods=['post'], url_path='reject', permission_classes=[IsDirectorOrAdmin])
    def reject(self, request, pk=None):
        remarks = (request.data.get('remarks') or '').strip()
        if not remarks:
            raise ValidationError({'detail': 'Please give a reason for rejecting this leave.'})
        with transaction.atomic():
            leave_req = LeaveRequest.objects.select_for_update().get(pk=self.get_object().pk)
            self._check_reviewable(request, leave_req)
            leave_req.status = 'REJECTED'
            leave_req.reviewed_by = request.user
            leave_req.review_remarks = remarks
            leave_req.save()
            if leave_req.leave_type.code in (rules.CL_CODE, rules.COMP_CODE):
                rebalance_lop(leave_req.employee, leave_req.start_date.year)
        return Response(LeaveRequestSerializer(leave_req).data)

    @action(detail=False, methods=['get'], url_path='summary')
    def summary(self, request):
        """Leave position for the logged-in person (Director/Admin: ?employee=<id> for anyone):
        Casual Leave this month and month by month, Comp-off this month, WFH this week."""
        employee = get_employee(request.user)
        emp_param = request.query_params.get('employee')
        if emp_param and is_director_or_admin(request.user):
            from apps.employees.models import Employee
            employee = hide_admin_attendance(request.user, Employee.objects.filter(pk=emp_param), path='').first()
        if employee is None:
            return Response({'detail': 'No employee profile.'}, status=400)
        today = timezone.localdate()
        cl_months, _ = rules.cl_plan(employee, today.year, statuses=('APPROVED',))
        cl_pending, _ = rules.cl_plan(employee, today.year)
        comp_months, _ = rules.comp_plan(employee, today.year, statuses=('APPROVED',))
        comp_pending, _ = rules.comp_plan(employee, today.year)
        this = today.month - 1
        nxt = cl_months[this + 1] if this < 11 else None
        by_month = rules.leave_by_month(employee, today.year)
        return Response({
            'employee': employee.id,
            'today': today.isoformat(),
            'cl': {
                'this_month': cl_months[this],
                'this_month_after_pending': cl_pending[this]['remaining'],
                'next_month': nxt,
                'year_used': sum(m['used'] for m in cl_months),
                'lop_year': sum(m['lop'] for m in by_month),
                'months': cl_months,
                'rule': f'1 Casual Leave each month; unused ones carry forward, but at most {rules.CL_MAX_HOLD} at a time. Unused leave lapses at year end.',
            },
            'comp': {
                'this_month': comp_months[this],
                'this_month_after_pending': comp_pending[this]['remaining'],
                'expires_on': rules.month_end(today).isoformat(),
                'credits': CompOffCreditSerializer(
                    CompOffCredit.objects.filter(employee=employee, earned_on__year=today.year, earned_on__month=today.month), many=True).data,
            },
            'year': today.year,
            'by_month': by_month,
            'year_totals': {k: sum(m[k] for m in by_month) for k in ('cl', 'comp', 'lop', 'no_checkin', 'other', 'total', 'pending')},
            'lop_dates_year': [x for m in by_month for x in m['lop_dates']],
            'wfh': {
                'this_week': rules.wfh_days_this_week(employee, today),
                'limit': rules.WFH_MAX_PER_WEEK,
            },
        })

    @action(detail=False, methods=['get'], url_path='balances')
    def balances(self, request):
        """Leave Balance tab (owner, 16 Dec 2026): leave still available for each person this month.
        Director/Admin: every active employee (the Director never sees the Admin); others: only themselves."""
        from apps.employees.models import Employee
        today = timezone.localdate()
        if is_director_or_admin(request.user):
            people = hide_admin_attendance(request.user, Employee.objects.filter(employment_status='ACTIVE'), path='')
        else:
            me = get_employee(request.user)
            people = Employee.objects.filter(pk=me.pk) if me else Employee.objects.none()
        people = people.select_related('designation', 'department').order_by('full_name')
        this = today.month - 1
        rows = []
        for e in people:
            cl_appr, _ = rules.cl_plan(e, today.year, statuses=('APPROVED',))
            cl_all, _ = rules.cl_plan(e, today.year)
            comp_all, _ = rules.comp_plan(e, today.year)
            by_month = rules.leave_by_month(e, today.year)
            rows.append({
                'employee': e.id,
                'employee_name': e.full_name,
                'employee_id_code': e.employee_id,
                'designation': getattr(e.designation, 'title', '') or '',
                'department': getattr(e.department, 'name', '') or '',
                'cl_available': cl_all[this]['remaining'],
                'cl_month_total': cl_all[this]['available'],
                'cl_used_year': sum(m['used'] for m in cl_appr),
                'comp_available': comp_all[this]['remaining'],
                'lop_year': sum(m['lop'] for m in by_month),
                'pending_days': sum(m['pending'] for m in by_month),
                'wfh_this_week': rules.wfh_days_this_week(e, today),
            })
        return Response({'month': rules.MONTHS[this], 'year': today.year, 'results': rows})

    @action(detail=True, methods=['post'], url_path='revoke', permission_classes=[IsDirectorOrAdmin])
    def revoke(self, request, pk=None):
        """Director/Admin: the person came to work on approved leave day(s). Those days are
        returned to their leave balance. Body: {dates: ['YYYY-MM-DD', ...] (default: all), reason}."""
        reason = (request.data.get('reason') or '').strip()
        if not reason:
            raise ValidationError({'detail': 'Please give a reason (for example, came to work on these days).'})
        with transaction.atomic():
            leave_req = LeaveRequest.objects.select_for_update().get(pk=self.get_object().pk)
            if leave_req.status != 'APPROVED':
                raise ValidationError({'detail': 'Only approved leave can be revoked.'})
            if leave_req.employee == get_employee(request.user) and request.user.role != 'admin':
                raise PermissionDenied('The Admin must revoke your own leave. (Checking in on a leave day also returns that day.)')
            dates = request.data.get('dates') or [d.isoformat() for d in leave_days_left(leave_req)]
            n = revoke_leave_days(leave_req, dates, request.user, reason)
        from apps.notifications.services import notify
        notify([leave_req.employee], 'Leave revoked: days returned',
               f'{n} day(s) of your {leave_req.leave_type.name} were revoked because you came to work, and returned to your balance. {reason}',
               'LEAVE', '/leave', 'SUCCESS')
        return Response(LeaveRequestSerializer(leave_req).data)

    def perform_destroy(self, instance):
        """Permanent delete (owner, 9 Dec 2026): Director/Admin, not their own (the Admin may).
        Approved leave is undone first: paid days go back to the balance and the LEAVE attendance
        marks it made are removed; then freed CL/comp-off turns other LOP back into paid leave."""
        user = self.request.user
        if not is_director_or_admin(user):
            raise PermissionDenied('Only the Director and Admin can delete leave requests.')
        if instance.employee == get_employee(user) and user.role != 'admin':
            raise PermissionDenied('The Admin must delete your own leave.')
        with transaction.atomic():
            req = LeaveRequest.objects.select_for_update().get(pk=instance.pk)
            employee, year, code = req.employee, req.start_date.year, req.leave_type.code
            if req.status == 'APPROVED':
                days = leave_days_left(req)
                w = Decimal(str(rules.day_weight(req)))
                not_balance = set(req.lop_dates or []) | set(req.comp_dates or [])
                paid = Decimal(len([d for d in days if d.isoformat() not in not_balance])) * w
                balance = get_balance(employee, req.leave_type, year)
                if balance is not None and paid:
                    balance.used_days = max(Decimal('0'), balance.used_days - paid)
                    balance.save()
                AttendanceRecord.objects.filter(employee=employee, date__in=days, status='LEAVE',
                                                check_in_time__isnull=True).delete()
            req.delete()   # recorded in the audit log
            if code in (rules.CL_CODE, rules.COMP_CODE):
                rebalance_lop(employee, year)

    @action(detail=True, methods=['post'], url_path='cancel')
    def cancel(self, request, pk=None):
        leave_req = self.get_object()
        if leave_req.employee != get_employee(request.user):
            raise PermissionDenied('You can only cancel your own leave request.')
        if leave_req.status != 'PENDING':
            raise ValidationError({'detail': 'Only a pending request can be cancelled.'})
        with transaction.atomic():
            leave_req.status = 'CANCELLED'
            leave_req.save()
            if leave_req.leave_type.code in (rules.CL_CODE, rules.COMP_CODE):
                rebalance_lop(leave_req.employee, leave_req.start_date.year)
        return Response(LeaveRequestSerializer(leave_req).data)



class CompOffViewSet(viewsets.ModelViewSet):
    """Compensatory-off credits. Director/Admin grant them (owner, 1 Dec 2026); everyone sees their own."""
    serializer_class = CompOffCreditSerializer
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ['get', 'post', 'delete', 'head', 'options']

    def get_queryset(self):
        qs = hide_admin_attendance(self.request.user, CompOffCredit.objects.select_related('employee', 'granted_by').all())
        if not is_director_or_admin(self.request.user):
            me = get_employee(self.request.user)
            return qs.filter(employee=me) if me else qs.none()
        if self.request.query_params.get('employee'):
            qs = qs.filter(employee_id=self.request.query_params['employee'])
        return qs

    def perform_create(self, serializer):
        if not is_director_or_admin(self.request.user):
            raise PermissionDenied('Only the Director or Admin can grant a compensatory off.')
        data = serializer.validated_data
        if data['employee'] == get_employee(self.request.user) and self.request.user.role != 'admin':
            raise PermissionDenied('The Admin must grant your own compensatory off.')
        if self.request.user.role == 'director' and data['employee'].user_id and data['employee'].user.role == 'admin':
            raise PermissionDenied("The Admin records their own compensatory off.")
        if data['employee'].employment_status != 'ACTIVE':   # 22 Dec 2026 gap fix
            raise ValidationError({'detail': f"{data['employee'].full_name} is no longer active."})
        if data['earned_on'] > timezone.localdate():
            raise ValidationError({'detail': 'Choose the off day they already worked (today or earlier).'})
        from apps.attendance.holidays import is_working_day
        if is_working_day(data['earned_on']):
            # Logic-gap fix (2 Dec 2026): comp-off is for working on a Sunday or a holiday only.
            raise ValidationError({'detail': f"{data['earned_on']:%a %d %b %Y} is a normal working day. A comp-off is only "
                                             'for working on a Sunday or a holiday.'})
        if not AttendanceRecord.objects.filter(employee=data['employee'], date=data['earned_on'],
                                               check_in_time__isnull=False).exists():
            # Logic-gap fix (3 Dec 2026): they must have checked in that day.
            raise ValidationError({'detail': f"{data['employee'].full_name} did not check in on {data['earned_on']:%a %d %b %Y}. "
                                             'A comp-off is only for a day they actually worked (checked in).'})
        if not (data.get('reason') or '').strip():
            raise ValidationError({'detail': 'Please say which off day they worked and why.'})
        if CompOffCredit.objects.filter(employee=data['employee'], earned_on=data['earned_on']).exists():
            raise ValidationError({'detail': 'A comp-off for this person and day already exists.'})
        with transaction.atomic():
            credit = serializer.save(granted_by=self.request.user)
            rebalance_lop(credit.employee, credit.earned_on.year)
        from apps.notifications.services import notify
        notify([credit.employee], 'Compensatory off granted',
               f'1 comp-off for working on {credit.earned_on:%d %b %Y}. Use it by {rules.month_end(credit.earned_on):%d %b %Y}.',
               'LEAVE', '/leave', 'SUCCESS')

    def perform_destroy(self, instance):
        if not is_director_or_admin(self.request.user):
            raise PermissionDenied('Only the Director or Admin can remove a compensatory off.')
        months, _ = rules.comp_plan(instance.employee, instance.earned_on.year)
        m = months[instance.earned_on.month - 1]
        if m['earned'] - 1 < m['used']:
            raise ValidationError({'detail': 'This comp-off is already used (or requested). Cancel that leave first.'})
        instance.delete()


def _wfh_days_worked(wfh):
    """Attendance records in this request's dates where the person already checked in from home."""
    return list(AttendanceRecord.objects.filter(employee=wfh.employee, date__gte=wfh.start_date, date__lte=wfh.end_date,
                                                status='WFH', check_in_time__isnull=False).order_by('date'))


class WFHRequestViewSet(viewsets.ModelViewSet):
    """Work from home (owner, 1 Dec 2026): apply in advance or on the day (no weekly limit since 16 Dec 2026),
    approved by Director/Admin (never their own). Everyone sees only their own; Director/Admin see all."""
    serializer_class = WFHRequestSerializer
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ['get', 'post', 'head', 'options']

    def get_queryset(self):
        qs = hide_admin_attendance(self.request.user, WFHRequest.objects.select_related('employee', 'reviewed_by').all())
        if not is_director_or_admin(self.request.user):
            me = get_employee(self.request.user)
            return qs.filter(employee=me) if me else qs.none()
        p = self.request.query_params
        if p.get('status'):
            qs = qs.filter(status=p['status'])
        if p.get('employee'):
            qs = qs.filter(employee_id=p['employee'])
        return qs

    def perform_create(self, serializer):
        employee = get_employee(self.request.user)
        if employee is None:
            raise ValidationError({'detail': 'Your login is not linked to an employee profile.'})
        data = serializer.validated_data
        start, end = data['start_date'], data['end_date']
        if not (data.get('reason') or '').strip():
            raise ValidationError({'detail': 'Please give a reason for working from home.'})
        today = timezone.localdate()
        if start < today:
            raise ValidationError({'detail': 'Work from home can be applied for today or later dates only.'})
        if end < start:
            raise ValidationError({'detail': '"To date" cannot be before "From date".'})
        if start == today:
            # Owner, 18 Dec 2026: WFH for today only before the day starts, never after checking in or out.
            if AttendanceRecord.objects.filter(employee=employee, date=today, check_in_time__isnull=False).exists():
                raise ValidationError({'detail': 'You have already checked in today, so work from home cannot be applied '
                                                 'for today. Choose tomorrow or a later date.', 'code': 'wfh_after_check_in'})
            from apps.attendance.views import is_free_role
            deadline = rules.wfh_today_deadline(employee)
            if not is_free_role(employee) and timezone.localtime().time() > deadline:
                raise ValidationError({'detail': f'Work from home for today must be applied at least {rules.WFH_NOTICE_MINUTES} '
                                                 f'minutes before your start time (by {ampm(deadline)}). It is too late for today; '
                                                 'choose tomorrow or a later date.', 'code': 'wfh_too_late'})
        days = working_days(start, end)
        if not days:
            _holiday_check(self.request, start, end, days, 'work from home')
            raise ValidationError({'detail': 'The selected dates have no working days (Sunday and holidays are off).'})
        if WFHRequest.objects.filter(employee=employee, status__in=['PENDING', 'APPROVED'],
                                     start_date__lte=end, end_date__gte=start).exists():
            raise ValidationError({'detail': 'You already have a work-from-home request on some of these dates.'})
        if any(rules.active_dates(lv) & set(days) for lv in LeaveRequest.objects.filter(
                employee=employee, status__in=['PENDING', 'APPROVED'], start_date__lte=end, end_date__gte=start)):
            raise ValidationError({'detail': 'You have leave on some of these dates.'})
        problem = rules.wfh_problem(employee, days)
        if problem:
            raise ValidationError({'detail': problem})
        _holiday_check(self.request, start, end, days, 'work from home')   # 23 Dec 2026 gap fix
        if self.request.user.role == 'admin':
            # Owner, 9 Dec 2026: the Admin's work from home needs no approval.
            serializer.save(employee=employee, total_days=len(days), status='APPROVED', reviewed_by=self.request.user,
                            review_remarks='Recorded by the Admin (no approval needed)')
            return
        wfh = serializer.save(employee=employee, total_days=len(days), status='PENDING')
        from apps.notifications.services import notify, leaders
        when = rules.days_text(start, end)   # 23 Dec 2026: only the real days
        notify(leaders('admin') if self.request.user.role == 'director' else leaders('director', 'admin'), f'WFH request: {employee.full_name}', f'{when} ({len(days)} day(s)). {wfh.reason[:120]}',
               'LEAVE', '/leave?tab=wfh', 'WARNING')

    def _review(self, request, approve):
        remarks = (request.data.get('remarks') or '').strip()
        if not approve and not remarks:
            raise ValidationError({'detail': 'Please give a reason for rejecting.'})
        with transaction.atomic():
            wfh = WFHRequest.objects.select_for_update().get(pk=self.get_object().pk)
            if wfh.status != 'PENDING':
                raise ValidationError({'detail': f'This request is already {wfh.get_status_display().lower()}.'})
            if wfh.employee == get_employee(request.user):
                raise PermissionDenied('You cannot approve or reject your own work-from-home request.')
            if _is_director(wfh.employee) and request.user.role != 'admin':
                raise PermissionDenied("Only the Admin approves the Director's work from home.")
            if approve and wfh.employee.employment_status != 'ACTIVE':   # 22 Dec 2026 gap fix
                raise ValidationError({'detail': f'{wfh.employee.full_name} is no longer active, so this cannot be approved.'})
            wfh.status = 'APPROVED' if approve else 'REJECTED'
            wfh.reviewed_by = request.user
            wfh.review_remarks = remarks or ('Approved' if approve else '')
            wfh.save()
            worked = [] if approve else _wfh_days_worked(wfh)
            if worked:
                # Owner, 18 Dec 2026: rejected after they already checked in from home. The day stays as worked
                # from home (they did work), with a note so the Director/Admin can correct it if needed.
                stamp = f"{timezone.localtime():%d %b %Y} {ampm(timezone.localtime())}"
                who = request.user.get_full_name() or request.user.email
                for rec in worked:
                    rec.correction_notes = (f'{rec.correction_notes}\n[{stamp}] {who}: work-from-home request rejected '
                                            f'after checking in from home. Reason: {wfh.review_remarks}').strip()
                    rec.save(update_fields=['correction_notes'])
        from apps.notifications.services import notify
        when = rules.days_text(wfh.start_date, wfh.end_date)
        notify([wfh.employee], f'Work from home {"approved" if approve else "not approved"}', f'{when}. {wfh.review_remarks}',
               'LEAVE', '/leave?tab=wfh', 'SUCCESS' if approve else 'WARNING')
        data = WFHRequestSerializer(wfh).data
        if worked:
            data['worked_days'] = [f'{r.date:%a %d %b}' for r in worked]
        return Response(data)

    @action(detail=True, methods=['post'], url_path='approve', permission_classes=[IsDirectorOrAdmin])
    def approve(self, request, pk=None):
        return self._review(request, True)

    @action(detail=True, methods=['post'], url_path='reject', permission_classes=[IsDirectorOrAdmin])
    def reject(self, request, pk=None):
        return self._review(request, False)

    @action(detail=True, methods=['post'], url_path='cancel')
    def cancel(self, request, pk=None):
        wfh = self.get_object()
        if wfh.employee != get_employee(request.user):
            raise PermissionDenied('You can only cancel your own request.')
        if wfh.status not in ('PENDING', 'APPROVED') or wfh.end_date < timezone.localdate():
            raise ValidationError({'detail': 'Only a pending or upcoming request can be cancelled.'})
        if _wfh_days_worked(wfh):
            # Owner, 18 Dec 2026: days already worked from home can't be taken back. Owner, 21 Dec 2026: the days
            # still ahead can be cancelled (so leave can be applied on them); the request then ends today.
            today = timezone.localdate()
            if wfh.end_date <= today:
                raise ValidationError({'detail': 'You have already checked in from home under this request, so it cannot be '
                                                 'cancelled. Ask the Director or Admin if a change is needed.'})
            wfh.end_date = today
            wfh.total_days = len(working_days(wfh.start_date, today))
            wfh.save()
            data = WFHRequestSerializer(wfh).data
            data['detail'] = f'The days after today are cancelled. Work from home until {today:%d %b} stays, as you already used it.'
            return Response(data)
        wfh.status = 'CANCELLED'
        wfh.save()
        return Response(WFHRequestSerializer(wfh).data)
