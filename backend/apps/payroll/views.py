"""Payroll API (owner, 3 Dec 2026). Only the Admin manages; everyone sees only their own pay."""
import csv
from apps.accounts.security import safe_csv_writer
from datetime import date
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import viewsets, permissions, mixins
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError, PermissionDenied
from rest_framework.response import Response

from apps.accounts.permissions import get_employee
from apps.audit.recorder import log_event
from apps.employees.models import Employee
from . import calc
from .models import Salary, PayrollRun, Payslip, SalaryAdvance, AdvanceRecovery, ArrearsLine, PayProfile
from .serializers import SalarySerializer, PayslipSerializer, PayrollRunSerializer, SalaryAdvanceSerializer, PayProfileSerializer


def is_payroll_admin(user):
    return bool(user and user.is_authenticated and (user.is_superuser or user.role == 'admin'))


class PayrollAdminOnly(permissions.BasePermission):
    message = 'Only the Admin manages payroll.'

    def has_permission(self, request, view):
        return is_payroll_admin(request.user)


def parse_month(value):
    try:
        y, m = str(value)[:7].split('-')
        return date(int(y), int(m), 1)
    except (ValueError, TypeError):
        raise ValidationError({'detail': 'Choose a month (YYYY-MM).'})


def _notify(recipients, title, message, level='INFO'):
    from apps.notifications.services import notify
    notify(recipients, title, message, 'PAYROLL', '/payroll', level)


# ---------------------------------------------------------------- salaries
class SalaryViewSet(viewsets.ModelViewSet):
    """Admin: set and revise salaries. Others: only their own salary history (read only)."""
    serializer_class = SalarySerializer
    pagination_class = None
    http_method_names = ['get', 'post', 'delete', 'head', 'options']

    def get_queryset(self):
        qs = Salary.objects.select_related('employee', 'set_by')
        if is_payroll_admin(self.request.user):
            emp = self.request.query_params.get('employee')
            return qs.filter(employee_id=emp) if emp else qs
        me = get_employee(self.request.user)
        return qs.filter(employee=me) if me else qs.none()

    def check_permissions(self, request):
        super().check_permissions(request)
        if request.method not in permissions.SAFE_METHODS and not is_payroll_admin(request.user):
            self.permission_denied(request, message='Only the Admin manages payroll.')

    def perform_create(self, serializer):
        data = serializer.validated_data
        Salary.objects.filter(employee=data['employee'], effective_from=data['effective_from']).delete()
        s = serializer.save(set_by=self.request.user)
        log_event('Salary set', 'Payroll', s.employee_id, s.employee.full_name,
                  details=f'New salary from {s.effective_from:%d %b %Y} (amount not logged).', request=self.request)

    def perform_destroy(self, instance):
        if Payslip.objects.filter(employee=instance.employee, run__status='FINALIZED',
                                  run__month__gte=calc.month_start(instance.effective_from)).exists():
            raise ValidationError({'detail': 'This salary was already used in a finalised payroll and cannot be removed. '
                                             'Add a new revision instead.'})
        instance.delete()

    @action(detail=False, methods=['get'], permission_classes=[PayrollAdminOnly])
    def overview(self, request):
        """Every active employee with their current salary (blank if not set yet)."""
        today = timezone.localdate()
        rows = []
        for e in Employee.objects.filter(employment_status='ACTIVE').select_related('designation').order_by('full_name'):
            cur = Salary.objects.filter(employee=e, effective_from__lte=calc.month_end(today)).order_by('-effective_from').first()
            nxt = Salary.objects.filter(employee=e, effective_from__gt=calc.month_end(today)).order_by('effective_from').first()
            rows.append({
                'employee': e.id, 'employee_name': e.full_name, 'employee_id_code': e.employee_id,
                'designation': getattr(e.designation, 'title', ''), 'date_of_joining': e.date_of_joining,
                'monthly_salary': cur.monthly_salary if cur else None, 'effective_from': cur.effective_from if cur else None,
                'current': SalarySerializer(cur).data if cur else None,
                'upcoming': {'monthly_salary': nxt.monthly_salary, 'effective_from': nxt.effective_from} if nxt else None,
                'has_pay_details': PayProfile.objects.filter(employee=e).exclude(bank_account='', pan='').exists(),
                'pay_details': PayProfileSerializer(PayProfile.objects.filter(employee=e).first()).data
                if PayProfile.objects.filter(employee=e).exists() else None,
            })
        return Response(rows)


# ---------------------------------------------------------------- monthly payroll
def payroll_people(month):
    """Active staff, plus people who left during or after this month (paid up to their last working day)."""
    return Employee.objects.filter(Q(employment_status='ACTIVE') | Q(last_working_day__gte=calc.month_start(month))) \
        .exclude(date_of_joining__gt=calc.month_end(month)).order_by('full_name')


def build_payslips(run):
    """(Re)calculate every payslip of a DRAFT run. Keeps the Admin's own adjustments."""
    month = run.month
    kept = {p.employee_id: p for p in run.payslips.all()}
    seen = set()
    for e in payroll_people(month):
        sal = calc.salary_row_for(e, month)
        if sal is None:
            continue
        old = kept.get(e.id)
        r = calc.compute(e, month, sal, calc.extras_of(old))
        fields = {k: r[k] for k in calc.SNAPSHOT_FIELDS}
        profile = PayProfile.objects.filter(employee=e).first()
        fields['payment_type'] = profile.get_payment_type_display() if profile else 'Bank transfer'
        Payslip.objects.update_or_create(run=run, employee=e, defaults=fields)
        seen.add(e.id)
    # People no longer in this payroll (made inactive / salary removed) drop out of a draft.
    run.payslips.exclude(employee_id__in=seen).delete()


def run_totals(run):
    slips = list(run.payslips.all())

    def total(field):
        return sum((getattr(p, field) for p in slips), Decimal('0'))
    return {
        'people': len(slips), 'fixed_earnings': total('monthly_salary'),
        'consolidated': sum((p.monthly_salary - p.pf - p.esi - p.professional_tax - p.tds - p.health_insurance
                             - p.fixed_other_deduction for p in slips), Decimal('0')),
        'gross': total('gross_pay'), 'lop_days': total('lop_days'),
        'lop_amount': total('lop_amount'), 'advance': total('advance_deduction'), 'additions': total('other_addition'),
        'deductions': total('total_deductions'), 'net': total('net_pay'), 'paid': sum(1 for p in slips if p.is_paid),
    }


class PayrollRunViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """Admin only: month view, prepare, finalise, reopen, mark paid, CSV."""
    serializer_class = PayrollRunSerializer
    permission_classes = [PayrollAdminOnly]
    pagination_class = None
    queryset = PayrollRun.objects.all()

    def _payload(self, run, month):
        today = timezone.localdate()
        missing = []
        for e in payroll_people(month):
            if calc.salary_for(e, month) is None:
                missing.append({'employee': e.id, 'employee_name': e.full_name, 'employee_id_code': e.employee_id})
        slips = run.payslips.select_related('employee__designation', 'employee__department', 'run') if run else []
        return {
            'month': month, 'month_over': calc.month_end(month) < today,
            'run': PayrollRunSerializer(run).data if run else None,
            'payslips': PayslipSerializer(slips, many=True).data if run else [],
            'totals': run_totals(run) if run else None,
            'no_salary': missing,
        }

    @action(detail=False, methods=['get'])
    def month(self, request):
        month = parse_month(request.query_params.get('month') or timezone.localdate().isoformat())
        run = PayrollRun.objects.filter(month=month).first()
        if run and run.status == 'DRAFT':
            build_payslips(run)  # a draft always shows the latest LOP and advances
        return Response(self._payload(run, month))

    @action(detail=False, methods=['post'])
    def prepare(self, request):
        month = parse_month(request.data.get('month'))
        if month > calc.month_start(timezone.localdate()):
            raise ValidationError({'detail': 'You can prepare payroll for this month or an earlier month only.'})
        with transaction.atomic():
            run, _ = PayrollRun.objects.get_or_create(month=month, defaults={'created_by': request.user})
            if run.status != 'DRAFT':
                raise ValidationError({'detail': 'This month is already finalised.'})
            build_payslips(run)
        return Response(self._payload(run, month))

    @action(detail=False, methods=['post'])
    def finalize(self, request):
        month = parse_month(request.data.get('month'))
        with transaction.atomic():
            run = PayrollRun.objects.select_for_update().filter(month=month).first()
            if run is None or run.status != 'DRAFT':
                raise ValidationError({'detail': 'Prepare the payroll for this month first.'})
            build_payslips(run)
            if not run.payslips.exists():
                raise ValidationError({'detail': 'No one has a salary set for this month.'})
            for p in run.payslips.select_related('employee'):
                r = calc.compute(p.employee, month, calc.salary_row_for(p.employee, month), calc.extras_of(p))
                p.lop_settled = r['unpaid_total']
                p.save(update_fields=['lop_settled'])
                for src, before, now, amount in r['arrear_lines']:
                    ArrearsLine.objects.create(payslip=p, source=src, days_before=before, days_after=now, amount=amount)
                    src.lop_settled = now
                    src.save(update_fields=['lop_settled'])
                for adv, take in r['advance_plan']:
                    adv = SalaryAdvance.objects.select_for_update().get(pk=adv.pk)
                    AdvanceRecovery.objects.create(advance=adv, payslip=p, amount=take)
                    adv.recovered += take
                    if adv.remaining <= 0:
                        adv.status = 'RECOVERED'
                    adv.save()
            run.status = 'FINALIZED'
            run.finalized_at = timezone.now()
            run.finalized_by = request.user
            run.save()
        _notify([p.employee for p in run.payslips.select_related('employee')], f'Salary details ready: {month:%B %Y}',
                f'Your salary details for {month:%B %Y} are ready. Open My Salary to see them.', 'SUCCESS')
        log_event('Payroll finalised', 'Payroll', run.pk, f'{month:%B %Y}', details=f'{run.payslips.count()} payslips.',
                  request=request)
        return Response(self._payload(run, month))

    @action(detail=False, methods=['post'])
    def reopen(self, request):
        """Undo a finalise (only while nothing is marked paid): advance recoveries are given back."""
        month = parse_month(request.data.get('month'))
        reason = (request.data.get('reason') or '').strip()
        if not reason:
            raise ValidationError({'detail': 'Please give a reason for reopening.'})
        with transaction.atomic():
            run = PayrollRun.objects.select_for_update().filter(month=month, status='FINALIZED').first()
            if run is None:
                raise ValidationError({'detail': 'This month is not finalised.'})
            if run.payslips.filter(is_paid=True).exists():
                raise ValidationError({'detail': 'Some salaries are already marked paid. Unmark them first.'})
            for line in ArrearsLine.objects.filter(payslip__run=run).select_related('source'):
                line.source.lop_settled = line.days_before
                line.source.save(update_fields=['lop_settled'])
                line.delete()
            for rec in AdvanceRecovery.objects.filter(payslip__run=run).select_related('advance'):
                adv = rec.advance
                adv.recovered = max(Decimal('0'), adv.recovered - rec.amount)
                adv.status = 'APPROVED'
                adv.save()
                rec.delete()
            run.status = 'DRAFT'
            run.finalized_at = None
            run.finalized_by = None
            run.save()
            build_payslips(run)
        log_event('Payroll reopened', 'Payroll', run.pk, f'{month:%B %Y}', details=reason, request=request)
        return Response(self._payload(run, month))

    @action(detail=False, methods=['post'], url_path='mark-paid')
    def mark_paid(self, request):
        """Body: month, ids (default all), paid (true/false), paid_on (default today)."""
        month = parse_month(request.data.get('month'))
        run = PayrollRun.objects.filter(month=month, status='FINALIZED').first()
        if run is None:
            raise ValidationError({'detail': 'Finalise the payroll before marking salaries paid.'})
        paid = str(request.data.get('paid', 'true')).lower() in ('true', '1', 'yes')
        ids = request.data.get('ids')
        qs = run.payslips.all() if not ids else run.payslips.filter(id__in=ids)
        on = request.data.get('paid_on') or timezone.localdate().isoformat()
        qs.update(is_paid=paid, paid_on=on if paid else None)
        return Response(self._payload(run, month))

    @action(detail=False, methods=['get'])
    def csv(self, request):
        month = parse_month(request.query_params.get('month'))
        run = PayrollRun.objects.filter(month=month).first()
        resp = HttpResponse(content_type='text/csv')
        resp['Content-Disposition'] = f'attachment; filename="AgenticX_Payroll_{month:%Y_%m}.csv"'
        w = safe_csv_writer(resp)
        cols = [('Employee ID', lambda p: p.employee.employee_id), ('Name', lambda p: p.employee.full_name),
                ('Basic', 'basic'), ('HRA', 'hra'), ('Conveyance', 'conveyance'), ('Other allowances', 'other_allowance'),
                ('Gross fixed earnings', 'monthly_salary'),
                ('Consolidated pay', lambda p: p.monthly_salary - p.pf - p.esi - p.professional_tax - p.tds
                 - p.health_insurance - p.fixed_other_deduction), ('Overtime hours', 'overtime_hours'), ('Overtime', 'overtime_amount'),
                ('Bonus', 'bonus'), ('Commission', 'commission'), ('Holiday pay', 'holiday_pay'), ('Other addition', 'other_addition'),
                ('Gross pay', 'gross_pay'), ('LOP days', 'lop_days'), ('LOP cut', 'lop_amount'), ('PF', 'pf'), ('ESI', 'esi'),
                ('Professional tax', 'professional_tax'), ('TDS', 'tds'), ('Health insurance', 'health_insurance'),
                ('Other fixed deduction', 'fixed_other_deduction'), ('Other deduction', 'other_deduction'),
                ('Arrears (+/-)', 'arrears_amount'), ('Advance', 'advance_deduction'), ('Total deductions', 'total_deductions'),
                ('Net pay', 'net_pay'), ('Hours worked', 'hours_worked'), ('Payment type', 'payment_type'),
                ('Paid', lambda p: 'Yes' if p.is_paid else 'No'), ('Paid on', lambda p: p.paid_on or ''), ('Note', 'adjustment_note')]
        w.writerow([c for c, _ in cols])
        for p in (run.payslips.select_related('employee') if run else []):
            w.writerow([f(p) if callable(f) else getattr(p, f) for _, f in cols])
        return resp


class PayslipViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet):
    """Admin: adjust other additions/deductions on a draft payslip. Everyone: own finalised payslips."""
    serializer_class = PayslipSerializer
    pagination_class = None
    http_method_names = ['get', 'patch', 'head', 'options']

    def get_queryset(self):
        qs = Payslip.objects.select_related('run', 'employee__designation', 'employee__department').order_by('-run__month')
        if is_payroll_admin(self.request.user):
            return qs
        me = get_employee(self.request.user)
        return qs.filter(employee=me, run__status='FINALIZED') if me else qs.none()

    def perform_update(self, serializer):
        if not is_payroll_admin(self.request.user):
            raise PermissionDenied('Only the Admin manages payroll.')
        p = serializer.instance
        if p.run.status != 'DRAFT':
            raise ValidationError({'detail': 'This month is finalised. Reopen it to change a payslip.'})
        d = serializer.validated_data
        if any(d.get(f, 0) < 0 for f in calc.EXTRA_FIELDS):
            raise ValidationError({'detail': 'Amounts cannot be negative.'})
        add = d.get('other_addition', p.other_addition)
        ded = d.get('other_deduction', p.other_deduction)
        if (add or ded) and not (d.get('adjustment_note', p.adjustment_note) or '').strip():
            raise ValidationError({'detail': 'Please add a note explaining the other addition or deduction.'})
        p = serializer.save()
        r = calc.compute(p.employee, p.run.month, calc.salary_row_for(p.employee, p.run.month), calc.extras_of(p))
        for k in calc.SNAPSHOT_FIELDS:
            setattr(p, k, r[k])
        p.save()


# ---------------------------------------------------------------- advances
class SalaryAdvanceViewSet(viewsets.ModelViewSet):
    """Everyone requests their own advance; the Admin approves or rejects (never their own).
    An approved advance is taken from the next salary that is not yet finalised."""
    serializer_class = SalaryAdvanceSerializer
    pagination_class = None
    http_method_names = ['get', 'post', 'head', 'options']

    def get_queryset(self):
        qs = SalaryAdvance.objects.select_related('employee', 'reviewed_by').prefetch_related('recoveries__payslip__run')
        if is_payroll_admin(self.request.user):
            emp = self.request.query_params.get('employee')
            return qs.filter(employee_id=emp) if emp else qs
        me = get_employee(self.request.user)
        # Owner, 9 Dec 2026: nobody (incl. the Director) sees the Admin's advances.
        return qs.filter(employee=me) if me else qs.none()

    def perform_create(self, serializer):
        me = get_employee(self.request.user)
        if me is None:
            raise ValidationError({'detail': 'Your login is not linked to an employee profile.'})
        if not (serializer.validated_data.get('reason') or '').strip():
            raise ValidationError({'detail': 'Please give a reason.'})
        if SalaryAdvance.objects.filter(employee=me, status='PENDING').exists():
            raise ValidationError({'detail': 'You already have an advance request waiting. Cancel it or wait for the Admin.'})
        if is_payroll_admin(self.request.user):
            # Owner, 9 Dec 2026: the Admin is the main role; their own advance is recorded as approved.
            serializer.save(employee=me, status='APPROVED', reviewed_by=self.request.user,
                            reviewed_at=timezone.now(), review_note='Recorded by the Admin',
                            recover_from=self._recover_from())
            return
        adv = serializer.save(employee=me)
        from apps.notifications.services import leaders
        _notify(leaders('admin'), f'Salary advance request: {me.full_name}',
                f'Rs {adv.amount:,.0f} requested. Reason: {adv.reason}', 'WARNING')

    def _review(self, request, pk, approve):
        note = (request.data.get('note') or '').strip()
        if not approve and not note:
            raise ValidationError({'detail': 'Please give a reason for rejecting.'})
        with transaction.atomic():
            adv = SalaryAdvance.objects.select_for_update().get(pk=pk)
            if adv.status != 'PENDING':
                raise ValidationError({'detail': f'This request is already {adv.get_status_display().lower()}.'})
            if not is_payroll_admin(request.user):
                raise PermissionDenied('Only the Admin decides salary advances.')
            if approve:
                salary = calc.salary_for(adv.employee, timezone.localdate())
                over = str(request.data.get('confirm_over', '')).lower() in ('true', '1', 'yes')
                if salary and adv.amount > salary and not over:
                    raise ValidationError({'detail': f'This advance (Rs {adv.amount:,.0f}) is more than one month\'s salary '
                                                     f'(Rs {salary:,.0f}). It will take more than one month to recover.',
                                           'code': 'advance_over_salary'})
            adv.status = 'APPROVED' if approve else 'REJECTED'
            adv.reviewed_by, adv.reviewed_at, adv.review_note = request.user, timezone.now(), note
            if approve:
                adv.recover_from = self._recover_from()
            adv.save()
        if approve:
            _notify([adv.employee], 'Salary advance approved',
                    f'Rs {adv.amount:,.0f} approved. It will be taken from your {adv.recover_from:%B %Y} salary.', 'SUCCESS')
        else:
            _notify([adv.employee], 'Salary advance not approved', f'Rs {adv.amount:,.0f}: {note}', 'WARNING')
        return Response(SalaryAdvanceSerializer(adv).data)

    @staticmethod
    def _recover_from():
        # "Fully from the next salary": the first month from now whose payroll is not finalised.
        m = calc.month_start(timezone.localdate())
        while PayrollRun.objects.filter(month=m, status='FINALIZED').exists():
            m = calc.next_month(m)
        return m

    @action(detail=True, methods=['post'])
    def approve(self, request, pk=None):
        return self._review(request, pk, True)

    @action(detail=True, methods=['post'])
    def reject(self, request, pk=None):
        return self._review(request, pk, False)

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        adv = self.get_object()
        if adv.employee != get_employee(request.user):
            raise PermissionDenied('You can only cancel your own request.')
        if adv.status != 'PENDING':
            raise ValidationError({'detail': 'Only a request that is still waiting can be cancelled.'})
        adv.status = 'CANCELLED'
        adv.save()
        return Response(SalaryAdvanceSerializer(adv).data)


# ---------------------------------------------------------------- pay details (masterfile)
class PayProfileViewSet(viewsets.ViewSet):
    """Private pay details (DOB, gender, PAN, PF UAN, ESI no., bank, IFSC, payment type).
    GET ?employee= / POST {employee, ...}: Admin. GET mine/: the person themselves."""
    permission_classes = [permissions.IsAuthenticated]

    def list(self, request):
        if not is_payroll_admin(request.user):
            raise PermissionDenied('Only the Admin manages payroll.')
        emp = request.query_params.get('employee')
        p = PayProfile.objects.filter(employee_id=emp).first() if emp else None
        return Response(PayProfileSerializer(p).data if p else {'employee': int(emp) if emp else None})

    def create(self, request):
        if not is_payroll_admin(request.user):
            raise PermissionDenied('Only the Admin manages payroll.')
        emp = Employee.objects.filter(pk=request.data.get('employee')).first()
        if emp is None:
            raise ValidationError({'detail': 'Choose an employee.'})
        p, _ = PayProfile.objects.get_or_create(employee=emp)
        ser = PayProfileSerializer(p, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        ser.save(updated_by=request.user)
        log_event('Pay details updated', 'Payroll', emp.pk, emp.full_name, details='Bank/ID details changed (not logged).', request=request)
        return Response(ser.data)

    @action(detail=False, methods=['get', 'post'])
    def mine(self, request):
        """The person's own payment details. POST: they fill in / correct them; the Admin is told."""
        me = get_employee(request.user)
        if me is None:
            return Response({'detail': 'No employee profile.'}, status=400)
        p = PayProfile.objects.filter(employee=me).first()
        if request.method == 'GET':
            return Response(PayProfileSerializer(p).data if p else None)
        p = p or PayProfile.objects.create(employee=me)
        ser = PayProfileSerializer(p, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        ser.save(updated_by=request.user)
        log_event('Pay details updated', 'Payroll', me.pk, me.full_name, details='Updated by the employee (values not logged).',
                  request=request)
        from apps.notifications.services import leaders
        _notify(leaders('admin'), f'Payment details updated: {me.full_name}',
                f'{me.full_name} updated their bank / payment details. Check them in Payroll > Salaries.', 'INFO')
        return Response(ser.data)


# ---------------------------------------------------------------- summaries
class PayrollSummaryViewSet(viewsets.ViewSet):
    permission_classes = [permissions.IsAuthenticated]

    @action(detail=False, methods=['get'])
    def me(self, request):
        """My Salary page: current salary, finalised payslips, advances (with what is still to be repaid)."""
        me = get_employee(request.user)
        if me is None:
            return Response({'detail': 'No employee profile.'}, status=400)
        today = timezone.localdate()
        salary = calc.salary_for(me, today)
        advances = list(SalaryAdvance.objects.filter(employee=me).prefetch_related('recoveries__payslip__run'))
        slips = (Payslip.objects.filter(employee=me, run__status='FINALIZED')
                 .select_related('run', 'employee__designation', 'employee__department').order_by('-run__month'))
        row = calc.salary_row_for(me, today)
        profile = PayProfile.objects.filter(employee=me).first()
        return Response({
            'monthly_salary': salary,
            'consolidated_pay': row.consolidated_pay if row else None,
            'structure': SalarySerializer(row).data if row else None,
            'pay_details': PayProfileSerializer(profile).data if profile else None,
            'per_day': (salary / calc.DAYS_BASIS).quantize(calc.TWO) if salary else None,
            'payslips': PayslipSerializer(slips, many=True).data,
            'advances': SalaryAdvanceSerializer(advances, many=True).data,
            'advance_remaining': sum((a.remaining for a in advances), Decimal('0')),
            'this_month_lop': calc.lop_for(me, today)[0],
            'this_month_lop_dates': calc.lop_for(me, today)[1],
        })

    @action(detail=False, methods=['get'], permission_classes=[PayrollAdminOnly])
    def admin(self, request):
        """Payroll home cards for the Admin."""
        approved = list(SalaryAdvance.objects.filter(status='APPROVED'))
        return Response({
            'advances_waiting': SalaryAdvance.objects.filter(status='PENDING').count(),
            'advances_outstanding': sum((a.remaining for a in approved), Decimal('0')),
            'advances_outstanding_people': len({a.employee_id for a in approved}),
            'no_salary': Employee.objects.filter(employment_status='ACTIVE').exclude(
                id__in=Salary.objects.values('employee_id')).count(),
        })
