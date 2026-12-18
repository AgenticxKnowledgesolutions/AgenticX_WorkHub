import datetime
from django.db import models
from django.conf import settings

class Department(models.Model):
    name = models.CharField(max_length=100, unique=True)
    code = models.CharField(max_length=20, unique=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.name} ({self.code})"

class Designation(models.Model):
    title = models.CharField(max_length=100)
    code = models.CharField(max_length=20, unique=True)
    department = models.ForeignKey(Department, on_delete=models.SET_NULL, null=True, blank=True, related_name='designations')
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.title

class CustomRole(models.Model):
    """A role name added by the Director/Admin (owner, 18 Dec 2026, option A), e.g. "Accountant".
    It works exactly like one of the built-in roles (base_role): that role decides what the person can do."""
    BASE_ROLES = [('manager', 'Manager / Team Lead'), ('trainer', 'Trainer'), ('receptionist', 'Receptionist')]
    name = models.CharField(max_length=60, unique=True)
    base_role = models.CharField(max_length=20, choices=BASE_ROLES)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class Employee(models.Model):
    STATUS_CHOICES = [
        ('ACTIVE', 'Active'),
        ('INACTIVE', 'Inactive'),
        ('RESIGNED', 'Resigned'),
    ]

    employee_id = models.CharField(max_length=30, unique=True)
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='employee')
    full_name = models.CharField(max_length=150)
    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=25, blank=True, null=True)
    date_of_joining = models.DateField()
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name='employees', null=True, blank=True)
    designation = models.ForeignKey(Designation, on_delete=models.PROTECT, related_name='employees', null=True, blank=True)
    custom_role = models.ForeignKey(CustomRole, on_delete=models.SET_NULL, null=True, blank=True, related_name='employees')
    reporting_manager = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='direct_reports')
    employment_status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='ACTIVE')
    # Last day they work (resigned/inactive, or serving notice). Paid up to this day (3 Dec 2026).
    last_working_day = models.DateField(null=True, blank=True)
    # Owner, 5 Dec 2026: each person's own working hours; attendance late / left early / half day use them.
    work_start = models.TimeField(default=datetime.time(9, 30))
    work_end = models.TimeField(default=datetime.time(17, 0))
    skills = models.TextField(blank=True, help_text="Comma-separated or JSON list of skills")
    # Emergency contact (owner, 28 Nov 2026: name and number are mandatory; checked in the serializer
    # so older records can still be saved by other actions until the Director fills them in).
    emergency_contact_name = models.CharField(max_length=100, blank=True, help_text='Name and relationship')
    emergency_contact_phone = models.CharField(max_length=25, blank=True)
    BLOOD_GROUPS = [(g, g) for g in ('A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-')]
    blood_group = models.CharField(max_length=3, choices=BLOOD_GROUPS, blank=True)  # owner request, 28 Nov 2026
    bio = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.full_name} [{self.employee_id}]"

