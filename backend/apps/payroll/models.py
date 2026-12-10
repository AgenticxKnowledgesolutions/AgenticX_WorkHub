"""Staff payroll (owner, 3 Dec 2026).

- Only the Admin manages payroll. Everyone else (Director included) sees only their own pay.
- One fixed monthly salary per person (Salary rows keep the history of revisions).
- Loss of Pay: one day = monthly salary / 30; cut = that x LOP days of the month (from Leave).
- Salary advance: requested by the employee, approved by the Admin, taken fully from the next
  month's salary (if that salary is not enough, the rest comes from the month after).
"""
from decimal import Decimal

from django.conf import settings
from django.db import models

from .crypto import EncryptedTextField

from apps.employees.models import Employee


class Salary(models.Model):
    """Monthly salary structure of one employee from a date (newest row on or before a month is used).
    Owner, 4 Dec 2026: earnings parts add up to the gross fixed earnings (monthly_salary); fixed monthly
    deductions (PF, ESI, professional tax, TDS, health insurance, other) are kept with it.
    **Consolidated pay** = gross fixed earnings - fixed deductions: the fixed pay the employee sees."""
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='salaries')
    # Earnings (gross pay parts). monthly_salary = their total (gross fixed earnings).
    basic = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    hra = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    conveyance = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    other_allowance = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    monthly_salary = models.DecimalField(max_digits=10, decimal_places=2, help_text='Gross fixed earnings = total of the parts')
    # Fixed monthly deductions
    pf = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    esi = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    professional_tax = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    tds = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    health_insurance = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    fixed_other_deduction = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    effective_from = models.DateField()
    note = models.CharField(max_length=200, blank=True)
    set_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['employee__full_name', '-effective_from']
        unique_together = ('employee', 'effective_from')

    EARNINGS = ('basic', 'hra', 'conveyance', 'other_allowance')
    DEDUCTIONS = ('pf', 'esi', 'professional_tax', 'tds', 'health_insurance', 'fixed_other_deduction')

    @property
    def fixed_deductions(self):
        return sum((getattr(self, f) or 0) for f in self.DEDUCTIONS)

    @property
    def consolidated_pay(self):
        """Fixed pay after all allowances and fixed deductions (owner, 4 Dec 2026)."""
        return (self.monthly_salary or 0) - self.fixed_deductions

    def save(self, *args, **kwargs):
        total = sum((getattr(self, f) or 0) for f in self.EARNINGS)
        if total:
            self.monthly_salary = total
        elif self.monthly_salary:          # only a total given: it is all Basic
            self.basic = self.monthly_salary
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.employee.full_name}: {self.monthly_salary} from {self.effective_from}'


class PayrollRun(models.Model):
    """The payroll of one month. DRAFT can be recalculated; FINALIZED is locked and visible to staff."""
    STATUS = [('DRAFT', 'Draft'), ('FINALIZED', 'Finalised')]
    month = models.DateField(unique=True, help_text='First day of the month')
    status = models.CharField(max_length=10, choices=STATUS, default='DRAFT')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    finalized_at = models.DateTimeField(null=True, blank=True)
    finalized_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    class Meta:
        ordering = ['-month']

    def __str__(self):
        return f'Payroll {self.month:%b %Y} ({self.status})'


class Payslip(models.Model):
    run = models.ForeignKey(PayrollRun, on_delete=models.CASCADE, related_name='payslips')
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='payslips')
    monthly_salary = models.DecimalField(max_digits=10, decimal_places=2)  # gross fixed earnings
    per_day = models.DecimalField(max_digits=10, decimal_places=2)
    # Earnings snapshot (from the salary structure)
    basic = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    hra = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    conveyance = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    other_allowance = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    # Monthly extras entered by the Admin
    overtime_hours = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    overtime_rate = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    overtime_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    bonus = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    commission = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    holiday_pay = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    # Deductions snapshot (from the salary structure)
    pf = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    esi = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    professional_tax = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    tds = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    health_insurance = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    fixed_other_deduction = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    # Totals
    gross_pay = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total_deductions = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    hours_worked = models.DecimalField(max_digits=7, decimal_places=2, default=0)
    not_joined_days = models.DecimalField(max_digits=4, decimal_places=1, default=0)
    lop_days = models.DecimalField(max_digits=4, decimal_places=1, default=0)
    lop_dates = models.JSONField(default=list, blank=True)
    after_leaving_days = models.DecimalField(max_digits=4, decimal_places=1, default=0)
    lop_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    # Corrections for earlier finalised months (+ paid back, - cut) and how many unpaid days this
    # payslip has been settled for (updated when a later month corrects it).
    arrears_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    arrears_note = models.CharField(max_length=500, blank=True)
    lop_settled = models.DecimalField(max_digits=4, decimal_places=1, default=0)
    advance_deduction = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    other_addition = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    other_deduction = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    adjustment_note = models.CharField(max_length=200, blank=True)
    net_pay = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    is_paid = models.BooleanField(default=False)
    paid_on = models.DateField(null=True, blank=True)
    payment_type = models.CharField(max_length=20, blank=True)

    class Meta:
        ordering = ['employee__full_name']
        unique_together = ('run', 'employee')

    def __str__(self):
        return f'{self.employee.full_name} {self.run.month:%b %Y}: {self.net_pay}'


class PayProfile(models.Model):
    """Private pay details of one employee (Admin only; the person sees their own). Shown on the slip."""
    GENDERS = [('', '—'), ('FEMALE', 'Female'), ('MALE', 'Male'), ('OTHER', 'Other')]
    PAYMENT_TYPES = [('BANK', 'Bank transfer'), ('UPI', 'UPI'), ('CHEQUE', 'Cheque'), ('CASH', 'Cash')]
    employee = models.OneToOneField(Employee, on_delete=models.CASCADE, related_name='pay_profile')
    date_of_birth = models.DateField(null=True, blank=True)
    gender = models.CharField(max_length=10, choices=GENDERS, blank=True)
    # Stored encrypted (security fix 5 Dec 2026, see crypto.py).
    pan = EncryptedTextField('PAN (tax ID)', blank=True)
    uan = EncryptedTextField('PF UAN', blank=True)
    esi_number = EncryptedTextField(blank=True)
    bank_name = models.CharField(max_length=100, blank=True)
    bank_account = EncryptedTextField(blank=True)
    ifsc = models.CharField(max_length=11, blank=True)
    payment_type = models.CharField(max_length=10, choices=PAYMENT_TYPES, default='BANK')
    updated_at = models.DateTimeField(auto_now=True)
    # Who last changed it (owner, 4 Dec 2026: employees enter their own details; the Admin sees them).
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    def __str__(self):
        return f'Pay profile {self.employee.full_name}'


class SalaryAdvance(models.Model):
    STATUS = [('PENDING', 'Waiting for approval'), ('APPROVED', 'Approved'), ('REJECTED', 'Rejected'),
              ('CANCELLED', 'Cancelled'), ('RECOVERED', 'Fully recovered')]
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='salary_advances')
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    reason = models.TextField()
    status = models.CharField(max_length=10, choices=STATUS, default='PENDING')
    recover_from = models.DateField(null=True, blank=True, help_text='First day of the month whose salary repays it')
    recovered = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    @property
    def remaining(self):
        if self.status not in ('APPROVED', 'RECOVERED'):
            return Decimal('0')
        return max(Decimal('0'), self.amount - self.recovered)

    def __str__(self):
        return f'Advance {self.employee.full_name} {self.amount} ({self.status})'


class ArrearsLine(models.Model):
    """A finalised payslip (payslip) that corrected an earlier month (source)."""
    payslip = models.ForeignKey(Payslip, on_delete=models.CASCADE, related_name='arrears_lines')
    source = models.ForeignKey(Payslip, on_delete=models.CASCADE, related_name='corrected_by')
    days_before = models.DecimalField(max_digits=4, decimal_places=1)
    days_after = models.DecimalField(max_digits=4, decimal_places=1)
    amount = models.DecimalField(max_digits=10, decimal_places=2)


class AdvanceRecovery(models.Model):
    """How much of an advance a finalised payslip took back."""
    advance = models.ForeignKey(SalaryAdvance, on_delete=models.CASCADE, related_name='recoveries')
    payslip = models.ForeignKey(Payslip, on_delete=models.CASCADE, related_name='recoveries')
    amount = models.DecimalField(max_digits=10, decimal_places=2)
