from django.db import models
from django.contrib.auth.models import AbstractUser

class User(AbstractUser):
    ROLE_CHOICES = [
        ('director', 'Director'),
        ('admin', 'Admin'),
        ('manager', 'Manager / Team Lead'),
        ('trainer', 'Trainer'),
        ('receptionist', 'Receptionist'),
        ('intern', 'Intern'),
    ]

    email = models.EmailField(unique=True)
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='intern')
    phone = models.CharField(max_length=20, blank=True, null=True)
    is_active_employee = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['username']

    def __str__(self):
        return f"{self.email} ({self.get_role_display()})"

    def role_name(self):
        """The role as people see it: an added role's name (e.g. "Accountant", owner 18 Dec 2026),
        else the built-in label."""
        emp = getattr(self, 'employee', None)
        cr = getattr(emp, 'custom_role', None) if emp is not None else None
        if cr is not None and cr.base_role == self.role:
            return cr.name
        return self.get_role_display()

class DynamicRole(models.Model):
    name = models.CharField(max_length=50, unique=True)
    code = models.CharField(max_length=30, unique=True)
    description = models.TextField(blank=True)
    permissions = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

