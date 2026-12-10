from django.db import models
from django.utils import timezone
from apps.employees.models import Employee

class Course(models.Model):
    STATUS_CHOICES = [
        ('ACTIVE', 'Active'),
        ('ARCHIVED', 'Archived'),
    ]

    PROGRAM_TYPES = [
        ('COURSE', 'Course'),
        ('INTERNSHIP', 'Internship'),
        # Owner, 2 Dec 2026
        ('WORKSHOP', 'Workshop'),
        ('ORIENTATION', 'Orientation'),
        ('FDP', 'Faculty Development Programme (FDP)'),
        ('WEBINAR', 'Webinar'),
    ]

    course_code = models.CharField(max_length=30, unique=True)
    title = models.CharField(max_length=200)
    program_type = models.CharField(max_length=20, choices=PROGRAM_TYPES, default='COURSE')
    duration_text = models.CharField(max_length=60, blank=True, help_text='As advertised, e.g. "4-6 Months"')
    MODE_CHOICES = [
        ('HYBRID', 'Hybrid'),
        ('OFFLINE', 'Offline'),
        ('ONLINE', 'Online'),
    ]
    delivery_mode = models.CharField(max_length=20, choices=MODE_CHOICES, blank=True)
    description = models.TextField(blank=True)
    duration_weeks = models.PositiveIntegerField(default=12, help_text='0 = not fixed')
    syllabus = models.TextField(blank=True, help_text="Structured syllabus or modules")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='ACTIVE')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.title} ({self.course_code})"

class Batch(models.Model):
    STATUS_CHOICES = [
        ('UPCOMING', 'Upcoming'),
        ('ONGOING', 'Ongoing'),
        ('COMPLETED', 'Completed'),
        ('PAUSED', 'Paused'),
    ]

    batch_id = models.CharField(max_length=40, unique=True)
    name = models.CharField(max_length=150)
    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name='batches')
    start_date = models.DateField()
    end_date = models.DateField()
    student_count = models.PositiveIntegerField(default=20)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='ONGOING')
    assigned_trainers = models.ManyToManyField(Employee, related_name='assigned_batches', blank=True)
    MODE_CHOICES = [
        ('OFFLINE', 'Offline (classroom)'),
        ('ONLINE', 'Online'),
        ('HYBRID', 'Hybrid'),
    ]
    class_timing = models.CharField(max_length=60, blank=True, help_text='e.g. 10:00 AM - 1:00 PM')
    class_days = models.CharField(max_length=60, blank=True, help_text='e.g. Mon - Fri')
    mode = models.CharField(max_length=20, choices=MODE_CHOICES, default='OFFLINE')
    venue = models.CharField(max_length=200, blank=True, help_text='Branch / room, or online meeting link')
    notes = models.TextField(blank=True)
    # Weekly timetable used by "Generate Classes" (owner request, 18 Nov 2026).
    # schedule_days: weekday numbers, Monday=0 ... Saturday=5, e.g. "0,1,2,3,4". Sunday is the weekly off.
    schedule_days = models.CharField(max_length=20, blank=True)
    schedule_start = models.TimeField(null=True, blank=True)
    schedule_end = models.TimeField(null=True, blank=True)
    schedule_trainer = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, blank=True,
                                         related_name='timetabled_batches')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    status_locked = models.BooleanField(default=False, help_text='True = status chosen by hand, not from the dates')

    def __str__(self):
        return f"{self.name} [{self.batch_id}]"

    # Status follows the dates automatically (owner request, 18 Nov 2026):
    # before start = Upcoming, between start and end = Ongoing, after end = Completed.
    # 26 Nov 2026 (owner request): the Director may also pick Upcoming/Ongoing/Completed by hand;
    # a hand-picked status (status_locked=True) and "Paused" are never changed automatically.
    @staticmethod
    def status_for_dates(start, end, today=None):
        today = today or timezone.localdate()
        if start and start > today:
            return 'UPCOMING'
        if end and end < today:
            return 'COMPLETED'
        return 'ONGOING'

    def save(self, *args, **kwargs):
        if self.status != 'PAUSED' and not self.status_locked:
            self.status = self.status_for_dates(self.start_date, self.end_date)
        super().save(*args, **kwargs)

    @classmethod
    def refresh_statuses(cls):
        """Move batches on as days pass (e.g. Ongoing -> Completed after the end date). Cheap: 3 queries."""
        today = timezone.localdate()
        auto = cls.objects.exclude(status='PAUSED').exclude(status_locked=True)
        auto.filter(start_date__gt=today).exclude(status='UPCOMING').update(status='UPCOMING')
        auto.filter(end_date__lt=today).exclude(status='COMPLETED').update(status='COMPLETED')
        auto.filter(start_date__lte=today, end_date__gte=today).exclude(status='ONGOING').update(status='ONGOING')

class ClassSchedule(models.Model):
    STATUS_CHOICES = [
        ('SCHEDULED', 'Scheduled'),
        ('IN_PROGRESS', 'In Progress'),
        ('COMPLETED', 'Completed'),
        ('CANCELLED', 'Cancelled'),
        ('RESCHEDULED', 'Rescheduled'),
    ]

    batch = models.ForeignKey(Batch, on_delete=models.CASCADE, related_name='classes')
    trainer = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='classes_taught')
    topic = models.CharField(max_length=250)
    scheduled_date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    # Room for this one class. Blank = use the batch's venue.
    classroom = models.CharField(max_length=200, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='SCHEDULED')
    completion_notes = models.TextField(blank=True)
    students_present_count = models.PositiveIntegerField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    completed_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    substitute_trainer = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, blank=True, related_name='substitute_classes')
    substitution_reason = models.TextField(blank=True)
    # True = created by "Generate Classes" and not changed since. Editing the class or giving it a
    # substitute sets this to False, so re-generating never overwrites hand-made changes.
    auto_generated = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['scheduled_date', 'start_time']

    def __str__(self):
        return f"{self.batch.name} - {self.topic} ({self.scheduled_date})"



class Student(models.Model):
    """A student in a batch (owner decision Q3/F6: name, phone, email; students never log in).
    Contact details are visible only to Director, Admin and that batch's trainers."""
    batch = models.ForeignKey(Batch, on_delete=models.CASCADE, related_name='students')
    name = models.CharField(max_length=150)
    phone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    STATUS_CHOICES = [
        ('ACTIVE', 'Active'),
        ('INACTIVE', 'Inactive'),
        ('COMPLETED', 'Completed'),
        ('DROPPED', 'Dropped'),
    ]
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='ACTIVE')
    enrolled_on = models.DateField(null=True, blank=True)
    qualification = models.CharField(max_length=200, blank=True, help_text='Qualification / college')
    city = models.CharField(max_length=100, blank=True)
    certificate_issued_on = models.DateField(null=True, blank=True)
    notes = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return f"{self.name} ({self.batch.batch_id})"
