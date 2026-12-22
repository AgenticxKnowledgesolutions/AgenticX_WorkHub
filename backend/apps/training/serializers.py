from rest_framework import serializers
from .models import Course, Batch, ClassSchedule, Student
from apps.employees.serializers import EmployeeSerializer


class CourseSerializer(serializers.ModelSerializer):
    batch_count = serializers.IntegerField(source='batches.count', read_only=True)

    class Meta:
        model = Course
        fields = '__all__'


class StudentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Student
        fields = '__all__'

    def validate_name(self, value):
        value = (value or '').strip()
        if not value:
            raise serializers.ValidationError('Student name is required.')
        return value


class BatchSerializer(serializers.ModelSerializer):
    course_title = serializers.CharField(source='course.title', read_only=True)
    course_code = serializers.CharField(source='course.course_code', read_only=True)
    program_type = serializers.CharField(source='course.program_type', read_only=True)
    trainers_detail = EmployeeSerializer(source='assigned_trainers', many=True, read_only=True)
    classes_count = serializers.SerializerMethodField()
    classes_completed = serializers.SerializerMethodField()
    progress_percent = serializers.SerializerMethodField()
    students_listed = serializers.IntegerField(source='students.count', read_only=True)

    class Meta:
        model = Batch
        fields = '__all__'

    def _counts(self, obj):
        statuses = [c.status for c in obj.classes.all()]
        done = statuses.count('COMPLETED')
        open_ = sum(1 for s in statuses if s in ('SCHEDULED', 'IN_PROGRESS', 'RESCHEDULED'))
        return done, open_

    def get_classes_count(self, obj):
        done, open_ = self._counts(obj)
        return done + open_

    def get_classes_completed(self, obj):
        return self._counts(obj)[0]

    def get_progress_percent(self, obj):
        # Batch progress = completed / (completed + scheduled); cancelled classes excluded.
        done, open_ = self._counts(obj)
        return round(100 * done / (done + open_)) if (done + open_) else None

    def validate(self, attrs):
        start = attrs.get('start_date', getattr(self.instance, 'start_date', None))
        end = attrs.get('end_date', getattr(self.instance, 'end_date', None))
        if start and end and end < start:
            raise serializers.ValidationError({'detail': 'End date cannot be before start date.'})
        trainers = attrs.get('assigned_trainers')
        if trainers is not None:
            not_trainers = [t.full_name for t in trainers if not (t.user and t.user.role == 'trainer')]
            if not_trainers:
                raise serializers.ValidationError({'detail': f'Only trainers can be assigned to a batch: {", ".join(not_trainers)}.'})
            # 22 Dec 2026 gap fix: people who left can't be newly added (ones already on the batch stay).
            already = set(self.instance.assigned_trainers.values_list('id', flat=True)) if self.instance else set()
            gone = [t.full_name for t in trainers if t.employment_status != 'ACTIVE' and t.id not in already]
            if gone:
                raise serializers.ValidationError({'detail': f'No longer active, so they can\'t be added: {", ".join(gone)}.'})
        return attrs


class ClassScheduleSerializer(serializers.ModelSerializer):
    batch_name = serializers.CharField(source='batch.name', read_only=True)
    batch_code = serializers.CharField(source='batch.batch_id', read_only=True)
    course_title = serializers.CharField(source='batch.course.title', read_only=True)
    program_type = serializers.CharField(source='batch.course.program_type', read_only=True)
    batch_venue = serializers.CharField(source='batch.venue', read_only=True)
    trainer_name = serializers.CharField(source='trainer.full_name', read_only=True)
    substitute_trainer_name = serializers.CharField(source='substitute_trainer.full_name', read_only=True)
    completed_by_name = serializers.SerializerMethodField()

    def get_completed_by_name(self, obj):
        u = obj.completed_by
        if not u:
            return ''
        emp = getattr(u, 'employee', None)
        return emp.full_name if emp else (u.get_full_name() or u.email)

    class Meta:
        model = ClassSchedule
        fields = '__all__'
        # Status, completion and substitution only change through their own buttons.
        read_only_fields = ['status', 'completion_notes', 'students_present_count', 'completed_at', 'completed_by',
                            'substitute_trainer', 'substitution_reason', 'auto_generated']

    def validate(self, attrs):
        batch = attrs.get('batch', getattr(self.instance, 'batch', None))
        trainer = attrs.get('trainer', getattr(self.instance, 'trainer', None))
        day = attrs.get('scheduled_date', getattr(self.instance, 'scheduled_date', None))
        start = attrs.get('start_time', getattr(self.instance, 'start_time', None))
        end = attrs.get('end_time', getattr(self.instance, 'end_time', None))

        if not (attrs.get('topic', getattr(self.instance, 'topic', '')) or '').strip():
            raise serializers.ValidationError({'detail': 'Topic is required.'})
        if start and end and end <= start:
            raise serializers.ValidationError({'detail': 'End time must be after start time.'})
        if trainer and trainer.employment_status != 'ACTIVE' and (self.instance is None or self.instance.trainer_id != trainer.id):
            raise serializers.ValidationError({'detail': f'{trainer.full_name} is no longer active. Choose another trainer.'})
        if batch and trainer and not batch.assigned_trainers.filter(id=trainer.id).exists():
            raise serializers.ValidationError({'detail': f'{trainer.full_name} is not assigned to batch {batch.batch_id}. Assign the trainer to the batch first.'})
        if batch and day and not (batch.start_date <= day <= batch.end_date):
            raise serializers.ValidationError({'detail': f'The class date must be within the batch dates ({batch.start_date} to {batch.end_date}).'})

        if batch and trainer and day and start and end:
            from .views import find_conflicts
            problems = find_conflicts(trainer, batch, day, start, end, exclude_id=getattr(self.instance, 'id', None))
            if problems:
                raise serializers.ValidationError({'detail': 'Schedule conflict: ' + ' '.join(problems)})
        return attrs
