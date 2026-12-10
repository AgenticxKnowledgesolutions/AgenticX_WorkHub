from django.db import models
from apps.employees.models import Employee

class DailyReport(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='daily_reports')
    report_date = models.DateField()
    completed_work = models.TextField(help_text="Key deliverables and tasks finished today")
    in_progress_work = models.TextField(blank=True, help_text="Activities currently underway")
    pending_work = models.TextField(blank=True, help_text="Pending items")
    blockers = models.TextField(blank=True, help_text="Challenges, technical blockers, or dependencies")
    tomorrow_plan = models.TextField(blank=True, help_text="Planned schedule for the next workday")
    classes_conducted = models.TextField(blank=True, help_text="For trainers: classes and sessions held")
    # Director review (owner decision, 26 Nov 2026)
    reviewed_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_comment = models.TextField(blank=True)
    submitted_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('employee', 'report_date')
        ordering = ['-report_date', '-submitted_at']

    def __str__(self):
        return f"Daily Report: {self.employee.full_name} ({self.report_date})"

