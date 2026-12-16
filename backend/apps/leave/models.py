from django.db import models
from django.conf import settings
from apps.employees.models import Employee

class LeaveType(models.Model):
    name = models.CharField(max_length=50, unique=True)
    code = models.CharField(max_length=20, unique=True)
    max_days_per_year = models.PositiveIntegerField(default=12)
    description = models.TextField(blank=True)
    # Only active types can be applied for (owner, 1 Dec 2026: Casual Leave + Compensatory Off only).
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.name} ({self.code})"

class LeaveBalance(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='leave_balances')
    leave_type = models.ForeignKey(LeaveType, on_delete=models.CASCADE)
    year = models.PositiveIntegerField(default=2026)
    allocated_days = models.DecimalField(max_digits=4, decimal_places=1, default=12.0)
    used_days = models.DecimalField(max_digits=4, decimal_places=1, default=0.0)

    class Meta:
        unique_together = ('employee', 'leave_type', 'year')

    @property
    def remaining_days(self):
        return max(0.0, float(self.allocated_days) - float(self.used_days))

    def __str__(self):
        return f"{self.employee.full_name} - {self.leave_type.code} ({self.remaining_days} remaining)"

class LeaveRequest(models.Model):
    STATUS_CHOICES = [
        ('PENDING', 'Pending Approval'),
        ('APPROVED', 'Approved'),
        ('REJECTED', 'Rejected'),
        ('CANCELLED', 'Cancelled'),
        ('REVOKED', 'Revoked (came to work)'),
    ]

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='leave_requests')
    leave_type = models.ForeignKey(LeaveType, on_delete=models.PROTECT)
    start_date = models.DateField()
    end_date = models.DateField()
    total_days = models.DecimalField(max_digits=4, decimal_places=1, default=1.0)
    reason = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    review_remarks = models.TextField(blank=True)
    affected_classes_count = models.PositiveIntegerField(default=0)
    # Revoke (owner, 28 Nov 2026): the person came to work on approved leave days, so those days
    # are taken off the leave and returned to their balance. All days revoked -> status REVOKED.
    revoked_dates = models.JSONField(default=list, blank=True)
    revoked_days = models.DecimalField(max_digits=4, decimal_places=1, default=0)
    revoke_notes = models.TextField(blank=True)
    # Loss of Pay (owner, 1 Dec 2026): Casual Leave days beyond the available balance, unpaid.
    lop_dates = models.JSONField(default=list, blank=True)
    # Comp-off inside a Casual Leave request (owner, 2 Dec 2026): when CL runs out, earned comp-off
    # days are used next, and only the rest becomes LOP.
    comp_dates = models.JSONField(default=list, blank=True)
    # No check-in by 5 PM -> Loss of Pay, created automatically (owner, 2 Dec 2026; attendance/no_checkin.py).
    auto_marked = models.BooleanField(default=False)
    # Half-day leave (owner, 1 Dec 2026): one date, first or second half; counts as 0.5 day.
    HALF_CHOICES = [('', 'Full day(s)'), ('FIRST', 'First half (morning)'), ('SECOND', 'Second half (afternoon)')]
    half_day = models.CharField(max_length=10, choices=HALF_CHOICES, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.employee.full_name}: {self.leave_type.code} ({self.start_date} to {self.end_date})"



class CompOffCredit(models.Model):
    """One compensatory-off day earned by working on an off day. Granted by Director/Admin only
    (owner, 1 Dec 2026). Must be used in the same month as earned_on."""
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='comp_off_credits')
    earned_on = models.DateField(help_text='The off day they worked')
    reason = models.CharField(max_length=255)
    granted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-earned_on']
        unique_together = ('employee', 'earned_on')

    def __str__(self):
        return f'Comp-off {self.employee.full_name} ({self.earned_on})'


class WFHRequest(models.Model):
    """Work-from-home request (owner, 1 Dec 2026): applied for in advance or on the day,
    no weekly limit since 16 Dec 2026, approved by Director/Admin."""
    STATUS_CHOICES = [
        ('PENDING', 'Pending Approval'),
        ('APPROVED', 'Approved'),
        ('REJECTED', 'Rejected'),
        ('CANCELLED', 'Cancelled'),
    ]
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='wfh_requests')
    start_date = models.DateField()
    end_date = models.DateField()
    total_days = models.PositiveIntegerField(default=1)
    reason = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    review_remarks = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'WFH {self.employee.full_name}: {self.start_date} to {self.end_date} ({self.status})'
