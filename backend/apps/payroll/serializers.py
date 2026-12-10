from rest_framework import serializers

from .models import Salary, PayrollRun, Payslip, SalaryAdvance, PayProfile


def _name(user):
    if not user:
        return ''
    emp = getattr(user, 'employee', None)
    return emp.full_name if emp else (user.get_full_name() or user.email)


class SalarySerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source='employee.full_name', read_only=True)
    employee_id_code = serializers.CharField(source='employee.employee_id', read_only=True)
    set_by_name = serializers.SerializerMethodField()
    fixed_deductions = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    consolidated_pay = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)

    class Meta:
        model = Salary
        fields = ['id', 'employee', 'employee_name', 'employee_id_code', 'basic', 'hra', 'conveyance', 'other_allowance',
                  'monthly_salary', 'pf', 'esi', 'professional_tax', 'tds', 'health_insurance', 'fixed_other_deduction',
                  'fixed_deductions', 'consolidated_pay', 'effective_from', 'note', 'set_by_name', 'created_at']
        extra_kwargs = {'monthly_salary': {'required': False}}
        validators = []  # same employee + date replaces the old row (done in the view)

    def get_set_by_name(self, obj):
        return _name(obj.set_by)

    def validate(self, attrs):
        for f in Salary.EARNINGS + Salary.DEDUCTIONS:
            if attrs.get(f, 0) < 0:
                raise serializers.ValidationError({'detail': 'Amounts cannot be negative.'})
        parts = sum(attrs.get(f, 0) for f in Salary.EARNINGS)
        if parts <= 0 and (attrs.get('monthly_salary') or 0) <= 0:
            raise serializers.ValidationError({'detail': 'Enter Basic pay (and any allowances).'})
        if sum(attrs.get(f, 0) for f in Salary.DEDUCTIONS) > (parts or attrs.get('monthly_salary') or 0):
            raise serializers.ValidationError({'detail': 'The fixed deductions are more than the earnings.'})
        return attrs


# What the Admin may change on a draft slip (monthly extras).
PAYSLIP_EDITABLE = ['overtime_hours', 'overtime_rate', 'bonus', 'commission', 'holiday_pay', 'other_addition',
                    'other_deduction', 'adjustment_note']


class PayslipSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source='employee.full_name', read_only=True)
    employee_id_code = serializers.CharField(source='employee.employee_id', read_only=True)
    designation = serializers.CharField(source='employee.designation.title', read_only=True, default='')
    department = serializers.CharField(source='employee.department.name', read_only=True, default='')
    month = serializers.DateField(source='run.month', read_only=True)
    run_status = serializers.CharField(source='run.status', read_only=True)
    master = serializers.SerializerMethodField()
    consolidated_pay = serializers.SerializerMethodField()

    def get_consolidated_pay(self, obj):
        """Fixed pay after allowances and fixed deductions (before Loss of Pay, extras and advances)."""
        return str(obj.monthly_salary - sum((getattr(obj, f) or 0) for f in
                   ('pf', 'esi', 'professional_tax', 'tds', 'health_insurance', 'fixed_other_deduction')))

    def get_master(self, obj):
        """Employee details for the slip (masterfile). Bank account is masked to the last 4 digits."""
        e = obj.employee
        prof = getattr(e, 'pay_profile', None)
        acct = (prof.bank_account if prof else '') or ''
        return {
            'employee_id': e.employee_id, 'name': e.full_name, 'job_title': getattr(e.designation, 'title', ''),
            'department': getattr(e.department, 'name', ''), 'join_date': e.date_of_joining,
            'leave_date': e.last_working_day, 'date_of_birth': prof.date_of_birth if prof else None,
            'gender': prof.get_gender_display() if prof and prof.gender else '',
            'pan': prof.pan if prof else '', 'uan': prof.uan if prof else '', 'esi_number': prof.esi_number if prof else '',
            'bank_name': prof.bank_name if prof else '', 'ifsc': prof.ifsc if prof else '',
            'bank_account': ('XXXX' + acct[-4:]) if len(acct) > 4 else acct,
        }

    class Meta:
        model = Payslip
        fields = ['id', 'run', 'month', 'run_status', 'employee', 'employee_name', 'employee_id_code', 'designation',
                  'department', 'master', 'basic', 'hra', 'conveyance', 'other_allowance', 'monthly_salary', 'consolidated_pay', 'per_day',
                  'overtime_hours', 'overtime_rate', 'overtime_amount', 'bonus', 'commission', 'holiday_pay', 'other_addition',
                  'gross_pay', 'not_joined_days', 'after_leaving_days', 'lop_days', 'lop_dates', 'lop_amount',
                  'pf', 'esi', 'professional_tax', 'tds', 'health_insurance', 'fixed_other_deduction', 'other_deduction',
                  'arrears_amount', 'arrears_note', 'advance_deduction', 'total_deductions', 'adjustment_note',
                  'net_pay', 'hours_worked', 'payment_type', 'is_paid', 'paid_on']
        read_only_fields = [f for f in fields if f not in PAYSLIP_EDITABLE]


class PayrollRunSerializer(serializers.ModelSerializer):
    finalized_by_name = serializers.SerializerMethodField()

    class Meta:
        model = PayrollRun
        fields = ['id', 'month', 'status', 'created_at', 'finalized_at', 'finalized_by_name']

    def get_finalized_by_name(self, obj):
        return _name(obj.finalized_by)


class SalaryAdvanceSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source='employee.full_name', read_only=True)
    employee_id_code = serializers.CharField(source='employee.employee_id', read_only=True)
    remaining = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    status_label = serializers.CharField(source='get_status_display', read_only=True)
    reviewed_by_name = serializers.SerializerMethodField()
    recoveries = serializers.SerializerMethodField()

    class Meta:
        model = SalaryAdvance
        fields = ['id', 'employee', 'employee_name', 'employee_id_code', 'amount', 'reason', 'status', 'status_label',
                  'recover_from', 'recovered', 'remaining', 'reviewed_by_name', 'reviewed_at', 'review_note',
                  'created_at', 'recoveries']
        read_only_fields = ['employee', 'status', 'recover_from', 'recovered', 'reviewed_at', 'review_note']

    def get_reviewed_by_name(self, obj):
        return _name(obj.reviewed_by)

    def get_recoveries(self, obj):
        return [{'month': r.payslip.run.month, 'amount': r.amount} for r in obj.recoveries.all()]

    def validate_amount(self, v):
        if v <= 0:
            raise serializers.ValidationError('Enter an amount above 0.')
        if v != v.to_integral_value():
            raise serializers.ValidationError('Enter the amount in whole rupees.')
        return v


class PayProfileSerializer(serializers.ModelSerializer):
    gender_label = serializers.CharField(source='get_gender_display', read_only=True)
    payment_type_label = serializers.CharField(source='get_payment_type_display', read_only=True)
    updated_by_name = serializers.SerializerMethodField()
    updated_by_self = serializers.SerializerMethodField()
    employee_name = serializers.CharField(source='employee.full_name', read_only=True)

    class Meta:
        model = PayProfile
        fields = ['employee', 'employee_name', 'date_of_birth', 'gender', 'gender_label', 'pan', 'uan', 'esi_number', 'bank_name',
                  'bank_account', 'ifsc', 'payment_type', 'payment_type_label', 'updated_at', 'updated_by_name',
                  'updated_by_self']
        extra_kwargs = {'pan': {'max_length': 10}, 'uan': {'max_length': 20}, 'esi_number': {'max_length': 20},
                        'bank_account': {'max_length': 30}}

    def get_updated_by_name(self, obj):
        return _name(obj.updated_by)

    def get_updated_by_self(self, obj):
        return bool(obj.updated_by_id and obj.employee.user_id == obj.updated_by_id)
        read_only_fields = ['employee']

    def validate_pan(self, v):
        import re
        v = (v or '').strip().upper()
        if v and not re.fullmatch(r'[A-Z]{5}[0-9]{4}[A-Z]', v):
            raise serializers.ValidationError('PAN looks like ABCDE1234F.')
        return v

    def validate_ifsc(self, v):
        import re
        v = (v or '').strip().upper()
        if v and not re.fullmatch(r'[A-Z]{4}0[A-Z0-9]{6}', v):
            raise serializers.ValidationError('IFSC looks like SBIN0001234.')
        return v

    def validate_bank_account(self, v):
        v = (v or '').replace(' ', '')
        if v and not v.isdigit():
            raise serializers.ValidationError('Bank account number should be digits only.')
        return v
