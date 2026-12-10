from django.db import models
from apps.employees.models import Employee
from apps.tasks.models import Task

class Meeting(models.Model):
    title = models.CharField(max_length=200)
    date_time = models.DateTimeField()
    duration_minutes = models.PositiveIntegerField(default=45)
    location_or_link = models.CharField(max_length=255, blank=True)
    agenda = models.TextField()
    meeting_notes = models.TextField(blank=True)
    organizer = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, related_name='organized_meetings')
    participants = models.ManyToManyField(Employee, related_name='attended_meetings', blank=True)
    is_cancelled = models.BooleanField(default=False)
    cancel_reason = models.TextField(blank=True)
    # Automatic reminder before the meeting (owner, 30 Nov 2026). Cleared when the time changes.
    reminder_sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-date_time']

    def __str__(self):
        return f"{self.title} ({self.date_time.strftime('%Y-%m-%d %H:%M')})"

class MeetingActionItem(models.Model):
    meeting = models.ForeignKey(Meeting, on_delete=models.CASCADE, related_name='action_items')
    description = models.TextField()
    assignee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='meeting_actions')
    due_date = models.DateField()
    is_completed = models.BooleanField(default=False)
    converted_task = models.ForeignKey(Task, on_delete=models.SET_NULL, null=True, blank=True, related_name='source_meeting_action')
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['due_date', 'id']

    def __str__(self):
        return f"Action: {self.description[:40]} -> {self.assignee.full_name}"

