from django.db import models
from django.conf import settings
from apps.employees.models import Employee

class Task(models.Model):
    PRIORITY_CHOICES = [
        ('HIGH', 'High'),
        ('MEDIUM', 'Medium'),
        ('LOW', 'Low'),
    ]

    STATUS_CHOICES = [
        ('ASSIGNED', 'Assigned'),
        ('ACKNOWLEDGED', 'Acknowledged'),
        ('IN_PROGRESS', 'In Progress'),
        ('PENDING', 'Pending'),
        ('SUBMITTED_FOR_REVIEW', 'Submitted for Review'),
        ('REWORK_REQUIRED', 'Rework Required'),
        ('COMPLETED', 'Completed'),
        ('CANCELLED', 'Cancelled'),
    ]

    CATEGORY_CHOICES = [
        ('OPERATIONAL', 'Operational'),
        ('TRAINING', 'Training / LMS'),
        ('ADMINISTRATIVE', 'Administrative'),
        ('CLIENT', 'Client / Placement'),
        ('RESEARCH', 'AI & Research'),
    ]

    RECURRENCE_CHOICES = [
        ('NONE', 'None (One-time)'),
        ('DAILY', 'Daily'),
        ('WEEKLY', 'Weekly'),
        ('MONTHLY', 'Monthly'),
    ]

    task_code = models.CharField(max_length=30, unique=True)
    title = models.CharField(max_length=250)
    description = models.TextField()
    category = models.CharField(max_length=30, choices=CATEGORY_CHOICES, default='OPERATIONAL')
    priority = models.CharField(max_length=20, choices=PRIORITY_CHOICES, default='MEDIUM')
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default='ASSIGNED')
    recurrence = models.CharField(max_length=20, choices=RECURRENCE_CHOICES, default='NONE')
    assigned_date = models.DateField(auto_now_add=True)
    start_date = models.DateField(null=True, blank=True)
    due_date = models.DateField()
    completed_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, blank=True, related_name='tasks_created')
    assignees = models.ManyToManyField(Employee, related_name='assigned_tasks', blank=True)
    # Personal to-do (owner, 21 Dec 2026): given to yourself, seen only by you, closed with "Mark as done", no review.
    is_personal = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"[{self.task_code}] {self.title}"

class TaskComment(models.Model):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name='comments')
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    comment = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Comment by {self.author} on {self.task.task_code}"

class TaskStatusHistory(models.Model):
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name='history')
    previous_status = models.CharField(max_length=30)
    new_status = models.CharField(max_length=30)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

