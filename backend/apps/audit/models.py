from django.db import models
from django.conf import settings

class AuditLog(models.Model):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    action = models.CharField(max_length=100)
    module = models.CharField(max_length=50)
    target_id = models.CharField(max_length=100, blank=True)
    target_label = models.CharField(max_length=255, blank=True, help_text='Readable name of the record, e.g. "Leave request: Rahul (2 Dec)"')
    details = models.TextField(blank=True)
    changes = models.JSONField(default=dict, blank=True, help_text='{field: [before, after]} - passwords/tokens never stored')
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-timestamp']
        indexes = [models.Index(fields=['module', 'timestamp']), models.Index(fields=['actor', 'timestamp'])]

    def __str__(self):
        return f"[{self.timestamp.strftime('%Y-%m-%d %H:%M')}] {self.actor} - {self.action} ({self.module})"

