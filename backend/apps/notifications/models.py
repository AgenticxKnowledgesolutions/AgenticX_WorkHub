from django.conf import settings
from django.db import models


class Notification(models.Model):
    """A message for one person about something that happened (task assigned, leave approved, ...).
    Live reminders ("report not submitted", "3 overdue tasks") are worked out on request in alerts.py
    and are not stored here."""

    CATEGORY_CHOICES = [
        ('TASK', 'Task'),
        ('LEAVE', 'Leave'),
        ('CLASS', 'Class / Batch'),
        ('MEETING', 'Meeting'),
        ('REPORT', 'Daily report'),
        ('DOCUMENT', 'Document'),
        ('ATTENDANCE', 'Attendance'),
        ('PAYROLL', 'Payroll'),
        ('SECURITY', 'Security'),
    ]
    LEVEL_CHOICES = [('INFO', 'Info'), ('SUCCESS', 'Success'), ('WARNING', 'Warning')]

    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notifications')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES)
    level = models.CharField(max_length=10, choices=LEVEL_CHOICES, default='INFO')
    title = models.CharField(max_length=200)
    message = models.TextField(blank=True)
    link = models.CharField(max_length=200, blank=True, help_text='Page in the app to open, e.g. /tasks')
    is_read = models.BooleanField(default=False)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [models.Index(fields=['recipient', 'is_read', '-created_at'])]

    def __str__(self):
        return f'{self.recipient} - {self.title}'
