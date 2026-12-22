import csv
import io
from datetime import date as date_cls, datetime, timedelta

from django.db import transaction

from django.db.models import Q
from django.utils import timezone
from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.response import Response
from rest_framework.pagination import PageNumberPagination

from apps.accounts.permissions import get_employee
from apps.leave.models import LeaveRequest
from .models import Course, Batch, ClassSchedule, Student
from .serializers import CourseSerializer, BatchSerializer, ClassScheduleSerializer, StudentSerializer
from apps.accounts.timefmt import ampm

# LMS & Training access rules (owner decision, 17 Nov 2026):
# - Director: manages everything (courses, batches, trainer assignment, classes, substitutes, students).
# - Admin: sees everything, view only.
# - Trainer: sees only their own batches (and students) and their own classes (as trainer or substitute);
#   records completion of their own classes.
# - Manager, Receptionist, Intern: no access to training.
# Delete (Director only, owner request 17 Nov 2026): a course only when no batch uses it; a batch only after
# typing its Batch ID to confirm (its classes and students are removed too); students freely.

OPEN_CLASS_STATUSES = ('SCHEDULED', 'IN_PROGRESS', 'RESCHEDULED')


class TrainingPagination(PageNumberPagination):
    # The training page loads full lists (history grows over the years).
    page_size = 50
    page_size_query_param = 'page_size'
    max_page_size = 2000


def is_director(user):
    return user.is_superuser or user.role == 'director'


def sees_all_training(user):
    return user.is_superuser or user.role in ('director', 'admin')


def has_training_access(user):
    return sees_all_training(user) or user.role == 'trainer'


def find_conflicts(trainer, batch, day, start, end, exclude_id=None):
    """Clashes for a class slot: the trainer's other classes (incl. as substitute),
    the batch's other classes, and the trainer's approved leave."""
    problems = []
    overlap = ClassSchedule.objects.filter(
        scheduled_date=day, status__in=OPEN_CLASS_STATUSES + ('COMPLETED',),
        start_time__lt=end, end_time__gt=start,
    )
    if exclude_id:
        overlap = overlap.exclude(id=exclude_id)
    t_clash = overlap.filter(Q(trainer=trainer, substitute_trainer__isnull=True) | Q(substitute_trainer=trainer)).first()
    if t_clash:
        problems.append(f'{trainer.full_name} already has "{t_clash.topic}" ({t_clash.batch.batch_id}) '
                        f'{ampm(t_clash.start_time)}-{ampm(t_clash.end_time)} that day.')
    if batch is not None:
        b_clash = overlap.filter(batch=batch).first()
        if b_clash:
            problems.append(f'Batch {batch.batch_id} already has "{b_clash.topic}" '
                            f'{ampm(b_clash.start_time)}-{ampm(b_clash.end_time)} that day.')
    on_leave = any(day.isoformat() not in (lv.revoked_dates or []) for lv in LeaveRequest.objects.filter(
        employee=trainer, status='APPROVED', start_date__lte=day, end_date__gte=day))
    if on_leave:
        problems.append(f'{trainer.full_name} is on approved leave that day.')
    return problems


class TrainingAccess(permissions.BasePermission):
    """Read: Director, Admin, Trainer. Change: Director only (individual actions may allow more)."""
    message = 'You do not have access to this part of LMS & Training.'

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated):
            return False
        if request.method in permissions.SAFE_METHODS:
            return True  # querysets are empty for roles without training access
        if getattr(view, 'action', None) in getattr(view, 'trainer_actions', ()):
            return has_training_access(user)
        if not is_director(user):
            self.message = 'Only the Director can change LMS & Training data.'
            return False
        return True


class CourseViewSet(viewsets.ModelViewSet):
    pagination_class = TrainingPagination
    serializer_class = CourseSerializer
    permission_classes = [TrainingAccess]  # delete = Director only

    def perform_destroy(self, instance):
        used = instance.batches.count()
        if used:
            raise ValidationError({'detail': f'This course has {used} batch(es). Delete those batches first, or mark the course "Archived".'})
        instance.delete()

    def get_queryset(self):
        qs = Course.objects.all().order_by('title')
        user = self.request.user
        if sees_all_training(user):
            return qs
        me = get_employee(user)
        if user.role == 'trainer' and me:
            return qs.filter(batches__assigned_trainers=me).distinct()
        return qs.none()


class BatchViewSet(viewsets.ModelViewSet):
    pagination_class = TrainingPagination
    serializer_class = BatchSerializer
    permission_classes = [TrainingAccess]  # delete = Director only

    def perform_destroy(self, instance):
        # Deleting a batch also removes its classes and student list. The screen asks the
        # Director to type the Batch ID to confirm; the server requires the same confirmation.
        if (self.request.query_params.get('confirm') or '').strip() != instance.batch_id:
            raise ValidationError({'detail': f'To delete, confirm by typing the Batch ID "{instance.batch_id}".'})
        instance.delete()
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get_queryset(self):
        Batch.refresh_statuses()  # keep Upcoming/Ongoing/Completed in step with today's date
        qs = Batch.objects.select_related('course').prefetch_related(
            'assigned_trainers', 'assigned_trainers__user', 'assigned_trainers__department',
            'assigned_trainers__designation', 'classes', 'students',
        ).order_by('-start_date')
        user = self.request.user
        if not sees_all_training(user):
            me = get_employee(user)
            if user.role == 'trainer' and me:
                qs = qs.filter(assigned_trainers=me).distinct()
            else:
                return qs.none()
        status_param = self.request.query_params.get('status')
        if status_param:
            qs = qs.filter(status=status_param)
        return qs

    def _sync_count(self, batch):
        # When a student list exists, the student count comes from the list.
        listed = Student.objects.filter(batch_id=batch.id).count()  # fresh count (not the cached list)
        if listed and batch.student_count != listed:
            batch.student_count = listed
            batch.save(update_fields=['student_count'])

    def perform_create(self, serializer):
        self._sync_count(serializer.save())

    def perform_update(self, serializer):
        """Logic-gap fix (2 Dec 2026): when the dates get shorter or a trainer is removed, the batch's
        future classes are tidied up too, after the Director confirms (confirm_changes=true):
        - open classes outside the new dates are cancelled,
        - open future classes of a removed trainer move to a remaining trainer of the batch."""
        batch = serializer.instance
        data = serializer.validated_data
        start = data.get('start_date', batch.start_date)
        end = data.get('end_date', batch.end_date)
        today = timezone.localdate()
        open_cls = ClassSchedule.objects.filter(batch=batch, status__in=['SCHEDULED', 'IN_PROGRESS', 'RESCHEDULED'])
        outside = open_cls.filter(Q(scheduled_date__lt=start) | Q(scheduled_date__gt=end))
        removed, keep = [], None
        if 'assigned_trainers' in data:
            new_ids = {t.id for t in data['assigned_trainers']}
            removed = [t for t in batch.assigned_trainers.all() if t.id not in new_ids]
            remaining = [t for t in data['assigned_trainers']]
            keep = next((t for t in remaining if batch.schedule_trainer_id == t.id), remaining[0] if remaining else None)
        moving = open_cls.filter(trainer__in=removed, scheduled_date__gte=today, scheduled_date__range=[start, end])
        n_out, n_move = outside.count(), moving.count()
        if (n_out or n_move) and str(self.request.data.get('confirm_changes', '')).lower() not in ('true', '1', 'yes'):
            parts = []
            if n_out:
                parts.append(f'{n_out} scheduled class(es) fall outside the new dates and will be cancelled')
            if n_move:
                parts.append(f'{n_move} future class(es) of {", ".join(t.full_name for t in removed)} will move to '
                             f'{keep.full_name if keep else "another trainer"}')
            raise ValidationError({'detail': '; '.join(parts) + '.', 'code': 'batch_change_confirm'})
        with transaction.atomic():
            saved = serializer.save()
            if n_out:
                for c in outside:
                    c.status = 'CANCELLED'
                    c.completion_notes = 'Cancelled: outside the batch dates after the dates were changed.'
                    c.save()
            if n_move and keep:
                for c in moving:
                    c.trainer = keep
                    if c.substitute_trainer_id == keep.id:
                        c.substitute_trainer = None
                    c.auto_generated = False
                    c.save()
            if removed and saved.schedule_trainer_id in {t.id for t in removed}:
                saved.schedule_trainer = keep
                saved.save(update_fields=['schedule_trainer'])
        self._sync_count(saved)

    @action(detail=True, methods=['post'], url_path='generate-classes')
    def generate_classes(self, request, pk=None):
        """Create all classes of a batch from a weekly timetable (Director only).
        Body: days = [0..5] (Mon=0 ... Sat=5), start_time, end_time, trainer_id.
        - Covers from today (or the batch start, if later) to the batch end date. Sundays are never used.
        - Days on which the batch already has a class are left as they are.
        - Days with a clash (trainer busy, trainer on approved leave) are skipped and reported.
        - Running it again replaces only future generated classes that nobody has changed
          (not completed, not cancelled, not edited, no substitute)."""
        batch = self.get_object()
        data = request.data
        try:
            days = sorted({int(d) for d in (data.get('days') or [])})
        except (TypeError, ValueError):
            raise ValidationError({'detail': 'Please tick the class days.'})
        if not days or any(d < 0 or d > 5 for d in days):
            raise ValidationError({'detail': 'Please tick at least one class day (Monday to Saturday).'})

        def parse_time(v):
            try:
                return datetime.strptime(str(v)[:5], '%H:%M').time()
            except (TypeError, ValueError):
                return None
        start, end = parse_time(data.get('start_time')), parse_time(data.get('end_time'))
        if not (start and end):
            raise ValidationError({'detail': 'Please enter the class start and end time.'})
        if end <= start:
            raise ValidationError({'detail': 'End time must be after start time.'})

        trainer = batch.assigned_trainers.filter(id=data.get('trainer_id') or 0).first()
        if not trainer:
            raise ValidationError({'detail': 'Please choose one of this batch\'s trainers.'})
        if trainer.employment_status != 'ACTIVE':   # 22 Dec 2026 gap fix
            raise ValidationError({'detail': f'{trainer.full_name} is no longer active. Choose another trainer of this batch.'})

        today = timezone.localdate()
        first_day = max(batch.start_date, today)
        if first_day > batch.end_date:
            raise ValidationError({'detail': 'This batch has already ended. Classes are generated only for today and later dates.'})

        names = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
        created, kept, skipped = 0, 0, []
        with transaction.atomic():
            # Remember the timetable on the batch (also shown on the batch card).
            batch.schedule_days = ','.join(str(d) for d in days)
            batch.schedule_start, batch.schedule_end, batch.schedule_trainer = start, end, trainer
            batch.class_days = ', '.join(names[d] for d in days)
            batch.class_timing = f'{ampm(start)} - {ampm(end)}'
            batch.save(update_fields=['schedule_days', 'schedule_start', 'schedule_end', 'schedule_trainer',
                                      'class_days', 'class_timing', 'updated_at'])

            # Replace future generated classes that nobody has touched.
            removed, _ = ClassSchedule.objects.filter(
                batch=batch, auto_generated=True, status='SCHEDULED', substitute_trainer__isnull=True,
                scheduled_date__gte=first_day,
            ).delete()

            remaining = ClassSchedule.objects.filter(batch=batch).exclude(status='CANCELLED')
            busy_days = set(remaining.filter(scheduled_date__gte=first_day).values_list('scheduled_date', flat=True))
            session = remaining.filter(scheduled_date__lt=first_day).count()

            from apps.attendance.holidays import holiday_map
            holidays = holiday_map(first_day, batch.end_date) if first_day <= batch.end_date else {}
            day = first_day
            while day <= batch.end_date:
                if day.weekday() in days and day in holidays:
                    skipped.append({'date': day.isoformat(), 'reason': f'Holiday: {holidays[day]}.'})
                elif day.weekday() in days:
                    if day in busy_days:
                        kept += 1
                        session += 1
                    else:
                        problems = find_conflicts(trainer, batch, day, start, end)
                        if problems:
                            skipped.append({'date': day.isoformat(), 'reason': ' '.join(problems)})
                        else:
                            session += 1
                            ClassSchedule.objects.create(
                                batch=batch, trainer=trainer, topic=f'Session {session}', scheduled_date=day,
                                start_time=start, end_time=end, auto_generated=True,
                            )
                            created += 1
                day += timedelta(days=1)

        msg = f'{created} class(es) created.'
        if kept:
            msg += f' {kept} day(s) already had a class and were left as they are.'
        if skipped:
            msg += f' {len(skipped)} day(s) skipped because of a clash.'
        return Response({'detail': msg, 'created': created, 'kept': kept, 'removed': removed, 'skipped': skipped})

    @action(detail=True, methods=['post'], url_path='import-students')
    def import_students(self, request, pk=None):
        """Upload a .csv or .xlsx. First row = headings: Name (required), Phone, Email,
        and optionally Qualification/College and City."""
        batch = self.get_object()
        upload = request.FILES.get('file')
        if not upload:
            raise ValidationError({'detail': 'Please choose a CSV or Excel file.'})
        name = upload.name.lower()
        try:
            if name.endswith('.csv'):
                text = upload.read().decode('utf-8-sig', errors='replace')
                rows = list(csv.reader(io.StringIO(text)))
            elif name.endswith('.xlsx'):
                import openpyxl
                wb = openpyxl.load_workbook(upload, read_only=True, data_only=True)
                rows = [[('' if v is None else str(v)) for v in r] for r in wb.active.iter_rows(values_only=True)]
            else:
                raise ValidationError({'detail': 'Only .csv or .xlsx files are supported.'})
        except ValidationError:
            raise
        except Exception:
            raise ValidationError({'detail': 'The file could not be read. Please check it is a valid CSV or Excel file.'})

        if not rows:
            raise ValidationError({'detail': 'The file is empty.'})
        headers = [h.strip().lower() for h in rows[0]]

        def col(*names):
            for n in names:
                for i, h in enumerate(headers):
                    if h == n or h.replace(' ', '') == n.replace(' ', ''):
                        return i
            return None

        i_name = col('name', 'student name', 'full name')
        i_phone = col('phone', 'mobile', 'phone number', 'contact')
        i_email = col('email', 'email id', 'e-mail', 'mail')
        i_qual = col('qualification', 'college', 'qualification / college', 'education')
        i_city = col('city', 'place', 'location', 'address')
        if i_name is None:
            raise ValidationError({'detail': 'The first row must have a "Name" column (and optionally "Phone" and "Email").'})

        existing_emails = {e.lower() for e in batch.students.exclude(email='').values_list('email', flat=True)}
        existing_phones = set(batch.students.exclude(phone='').values_list('phone', flat=True))
        added, skipped = 0, 0
        for r in rows[1:]:
            get = lambda i: (r[i].strip() if i is not None and i < len(r) and r[i] else '')
            s_name, s_phone, s_email = get(i_name), get(i_phone), get(i_email)
            s_qual, s_city = get(i_qual), get(i_city)
            if not s_name:
                continue
            if (s_email and s_email.lower() in existing_emails) or (s_phone and s_phone in existing_phones):
                skipped += 1
                continue
            Student.objects.create(batch=batch, name=s_name[:150], phone=s_phone[:30], email=s_email[:254],
                                   qualification=s_qual[:200], city=s_city[:100], enrolled_on=batch.start_date,
                                   status='COMPLETED' if batch.status == 'COMPLETED' else 'ACTIVE')
            added += 1
            if s_email:
                existing_emails.add(s_email.lower())
            if s_phone:
                existing_phones.add(s_phone)
        self._sync_count(batch)
        return Response({'detail': f'{added} student(s) added, {skipped} duplicate(s) skipped.', 'added': added, 'skipped': skipped})


class StudentViewSet(viewsets.ModelViewSet):
    pagination_class = TrainingPagination
    serializer_class = StudentSerializer
    permission_classes = [TrainingAccess]

    def get_queryset(self):
        qs = Student.objects.select_related('batch').all()
        user = self.request.user
        if not sees_all_training(user):
            me = get_employee(user)
            if user.role == 'trainer' and me:
                qs = qs.filter(batch__assigned_trainers=me).distinct()
            else:
                return qs.none()
        batch_param = self.request.query_params.get('batch')
        if batch_param:
            qs = qs.filter(batch_id=batch_param)
        return qs

    def _sync(self, batch):
        batch.student_count = Student.objects.filter(batch_id=batch.id).count()
        batch.save(update_fields=['student_count'])

    def perform_create(self, serializer):
        self._sync(serializer.save().batch)

    def perform_update(self, serializer):
        self._sync(serializer.save().batch)

    def perform_destroy(self, instance):
        batch = instance.batch
        instance.delete()
        self._sync(batch)


class ClassScheduleViewSet(viewsets.ModelViewSet):
    pagination_class = TrainingPagination
    serializer_class = ClassScheduleSerializer
    permission_classes = [TrainingAccess]
    http_method_names = ['get', 'post', 'put', 'patch', 'head', 'options']
    trainer_actions = ('complete_class',)

    def get_queryset(self):
        qs = ClassSchedule.objects.select_related('batch', 'batch__course', 'trainer', 'substitute_trainer').all()
        user = self.request.user
        if not sees_all_training(user):
            me = get_employee(user)
            if user.role == 'trainer' and me:
                qs = qs.filter(Q(trainer=me) | Q(substitute_trainer=me))
            else:
                return qs.none()

        date_param = self.request.query_params.get('date')
        batch_param = self.request.query_params.get('batch')
        trainer_param = self.request.query_params.get('trainer')
        if date_param:
            qs = qs.filter(scheduled_date=date_param)
        if batch_param:
            qs = qs.filter(batch_id=batch_param)
        if trainer_param:
            qs = qs.filter(Q(trainer_id=trainer_param) | Q(substitute_trainer_id=trainer_param))
        return qs.order_by('scheduled_date', 'start_time')

    def perform_update(self, serializer):
        if serializer.instance.status not in OPEN_CLASS_STATUSES:
            raise ValidationError({'detail': 'A completed or cancelled class cannot be edited.'})
        serializer.save(auto_generated=False)  # changed by hand: "Generate Classes" will leave it alone

    @action(detail=True, methods=['post'], url_path='complete')
    def complete_class(self, request, pk=None):
        cls = self.get_object()
        me = get_employee(request.user)
        # Owner decision (26 Nov 2026): only the trainer who takes the class (or the substitute) marks it
        # completed and writes the topics covered; the Director/Admin view them.
        if not (me and me.id in (cls.trainer_id, cls.substitute_trainer_id)):
            raise PermissionDenied('Only the trainer taking this class (or the substitute) can mark it completed.')
        if cls.status not in OPEN_CLASS_STATUSES:
            raise ValidationError({'detail': f'This class is already {cls.get_status_display().lower()}.'})
        if cls.scheduled_date > timezone.localdate():
            raise ValidationError({'detail': 'A class can be marked completed only on or after its date.'})

        present = request.data.get('students_present_count')
        if present in (None, ''):
            raise ValidationError({'detail': 'Please enter how many students were present.'})
        try:
            present = int(present)
        except (TypeError, ValueError):
            raise ValidationError({'detail': 'Students present must be a whole number.'})
        limit = Student.objects.filter(batch_id=cls.batch_id).count() or cls.batch.student_count
        if present < 0 or (limit and present > limit):
            raise ValidationError({'detail': f'Students present must be between 0 and {limit}.'})

        topics = (request.data.get('completion_notes') or '').strip()
        if not topics:
            raise ValidationError({'detail': 'Please write the topics covered in this class.'})

        cls.status = 'COMPLETED'
        cls.completion_notes = topics
        cls.students_present_count = present
        cls.completed_at = timezone.now()
        cls.completed_by = request.user
        cls.save()
        return Response(ClassScheduleSerializer(cls).data)

    @action(detail=False, methods=['get'], url_path='problems')
    def problems(self, request):
        """Director/Admin: upcoming classes with a trainer problem (on leave, inactive, removed from the batch),
        on a holiday or outside the batch dates. [{id, reason}]"""
        if not sees_all_training(request.user):
            raise PermissionDenied('Only the Director or Admin can see this.')
        from .checks import class_problems
        return Response([{'id': c.id, 'reason': r} for c, r in class_problems()])

    @action(detail=True, methods=['post'], url_path='cancel')
    def cancel_class(self, request, pk=None):
        cls = self.get_object()
        reason = (request.data.get('reason') or '').strip()
        if not reason:
            raise ValidationError({'detail': 'Please give a reason for cancelling the class.'})
        if cls.status not in OPEN_CLASS_STATUSES:
            raise ValidationError({'detail': f'This class is already {cls.get_status_display().lower()}.'})
        cls.status = 'CANCELLED'
        cls.completion_notes = f'Cancelled: {reason}'
        cls.save()
        return Response(ClassScheduleSerializer(cls).data)

    @action(detail=True, methods=['post'], url_path='substitute')
    def assign_substitute(self, request, pk=None):
        cls = self.get_object()
        if cls.status not in OPEN_CLASS_STATUSES:
            raise ValidationError({'detail': 'A substitute can only be assigned to a scheduled class.'})
        substitute_id = request.data.get('substitute_trainer_id')
        reason = (request.data.get('substitution_reason') or '').strip()
        if not substitute_id:
            raise ValidationError({'detail': 'Please choose a substitute trainer.'})
        if not reason:
            raise ValidationError({'detail': 'Please give a reason for the substitution.'})

        from apps.employees.models import Employee
        sub = Employee.objects.select_related('user').filter(id=substitute_id).first()
        if not sub or not (sub.user and sub.user.role == 'trainer'):
            raise ValidationError({'detail': 'The substitute must be a trainer.'})
        if sub.id == cls.trainer_id:
            raise ValidationError({'detail': 'The substitute must be a different trainer.'})
        if sub.employment_status != 'ACTIVE':   # 22 Dec 2026 gap fix
            raise ValidationError({'detail': f'{sub.full_name} is no longer active.'})
        problems = find_conflicts(sub, None, cls.scheduled_date, cls.start_time, cls.end_time, exclude_id=cls.id)
        if problems:
            raise ValidationError({'detail': 'Substitute not available: ' + ' '.join(problems)})

        cls.substitute_trainer = sub
        cls.substitution_reason = reason
        cls.auto_generated = False
        cls.save()
        return Response(ClassScheduleSerializer(cls).data)

    @action(detail=False, methods=['get'], url_path='check-conflict')
    def check_conflict(self, request):
        if not is_director(request.user):
            raise PermissionDenied('Only the Director schedules classes.')
        from apps.employees.models import Employee
        p = request.query_params
        trainer = Employee.objects.filter(id=p.get('trainer_id')).first()
        if not (trainer and p.get('date') and p.get('start_time') and p.get('end_time')):
            return Response({'detail': 'trainer_id, date, start_time and end_time are required.'}, status=400)
        batch = Batch.objects.filter(id=p.get('batch_id')).first() if p.get('batch_id') else None
        problems = find_conflicts(trainer, batch, p['date'], p['start_time'], p['end_time'])
        return Response({'has_conflict': bool(problems), 'conflicts_count': len(problems), 'messages': problems})
