from django.db import models
from django.conf import settings
from apps.employees.models import Employee

class OfficeLocation(models.Model):
    """An office where staff may check in. Set by the Director (Attendance page)."""
    name = models.CharField(max_length=100, default='Main office')
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    radius_m = models.PositiveIntegerField(default=150, help_text='Allowed distance from this point, in metres')
    is_active = models.BooleanField(default=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return f'{self.name} ({self.radius_m} m)'


class Holiday(models.Model):
    """Public holiday or company leave day (owner rule: Sunday + public holidays + company leave days are off).
    Set by the Director/Admin. Not a working day for leave, WFH, attendance (no Loss of Pay), daily reports
    and class generation."""
    KINDS = [('PUBLIC', 'Public holiday'), ('COMPANY', 'Company leave day')]
    date = models.DateField(unique=True)
    name = models.CharField(max_length=120)
    kind = models.CharField(max_length=10, choices=KINDS, default='PUBLIC')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['date']

    def __str__(self):
        return f'{self.date}: {self.name}'


class AttendanceRecord(models.Model):
    STATUS_CHOICES = [
        ('PRESENT', 'Present'),
        ('ABSENT', 'Absent'),
        ('HALF_DAY', 'Half Day'),
        ('LEAVE', 'On Leave'),
        ('WFH', 'Work From Home'),
    ]

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='attendance_records')
    date = models.DateField()
    check_in_time = models.TimeField(null=True, blank=True)
    check_out_time = models.TimeField(null=True, blank=True)
    total_hours = models.DecimalField(max_digits=4, decimal_places=2, default=0.00)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PRESENT')
    # Checked in but never checked out (found the next day; logic-gap fix 2 Dec 2026). Hours are unknown
    # until the Director/Admin corrects the record.
    missed_check_out = models.BooleanField(default=False)
    is_late = models.BooleanField(default=False)
    late_minutes = models.PositiveIntegerField(default=0)
    # Owner, 5 Dec 2026: the person's working hours on that day (copied at check-in) and leaving early.
    shift_start = models.TimeField(null=True, blank=True)
    shift_end = models.TimeField(null=True, blank=True)
    left_early = models.BooleanField(default=False)
    early_minutes = models.PositiveIntegerField(default=0)
    # Where the person punched (27 Nov 2026: trusted attendance). Office check-in is only allowed
    # inside the office area; WFH is allowed anywhere and the location is kept for the record.
    check_in_latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    check_in_longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    check_in_accuracy_m = models.PositiveIntegerField(null=True, blank=True)
    check_in_distance_m = models.PositiveIntegerField(null=True, blank=True, help_text='Distance from the office')
    check_in_office = models.ForeignKey('attendance.OfficeLocation', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    check_in_verified = models.BooleanField(default=False, help_text='Office check-in confirmed inside the office area')
    check_out_latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    check_out_longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    check_out_accuracy_m = models.PositiveIntegerField(null=True, blank=True)
    check_out_distance_m = models.PositiveIntegerField(null=True, blank=True)
    correction_notes = models.TextField(blank=True)
    corrected_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('employee', 'date')
        ordering = ['-date', 'employee__full_name']

    def __str__(self):
        return f"{self.employee.full_name} - {self.date} ({self.status})"


class AppSetting(models.Model):
    """Small key/value settings changed from the app (8 Dec 2026), e.g. the go-live date."""
    key = models.CharField(max_length=50, unique=True)
    value = models.CharField(max_length=200, blank=True)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    def __str__(self):
        return f'{self.key} = {self.value}'
