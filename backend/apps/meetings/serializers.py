from django.utils import timezone
from rest_framework import serializers

from apps.employees.models import Employee
from .models import Meeting, MeetingActionItem


class MeetingActionItemSerializer(serializers.ModelSerializer):
    assignee_name = serializers.CharField(source='assignee.full_name', read_only=True)
    assignee_code = serializers.CharField(source='assignee.employee_id', read_only=True)
    converted_task_code = serializers.CharField(source='converted_task.task_code', read_only=True)
    converted_task_status = serializers.CharField(source='converted_task.status', read_only=True)

    class Meta:
        model = MeetingActionItem
        fields = '__all__'
        read_only_fields = ['is_completed', 'completed_at', 'converted_task', 'created_at']

    def validate_description(self, v):
        v = (v or '').strip()
        if not v:
            raise serializers.ValidationError('Please describe the action.')
        return v

    def validate_assignee(self, emp):
        if emp.employment_status != 'ACTIVE':
            raise serializers.ValidationError(f'{emp.full_name} is not an active employee.')
        return emp


class MeetingSerializer(serializers.ModelSerializer):
    organizer_name = serializers.CharField(source='organizer.full_name', read_only=True)
    participants = serializers.PrimaryKeyRelatedField(many=True, queryset=Employee.objects.all(), required=False)
    participants_detail = serializers.SerializerMethodField()
    action_items = MeetingActionItemSerializer(many=True, read_only=True)
    status = serializers.SerializerMethodField()

    class Meta:
        model = Meeting
        fields = '__all__'
        read_only_fields = ['organizer', 'is_cancelled', 'cancel_reason', 'created_at', 'updated_at']

    def get_participants_detail(self, obj):
        return [{'id': p.id, 'full_name': p.full_name, 'employee_id': p.employee_id} for p in obj.participants.all()]

    def get_status(self, obj):
        if obj.is_cancelled:
            return 'CANCELLED'
        return 'UPCOMING' if obj.date_time >= timezone.now() else 'HELD'

    def validate_title(self, v):
        v = ' '.join((v or '').split())
        if not v:
            raise serializers.ValidationError('Please enter a title.')
        return v

    def validate_duration_minutes(self, v):
        if not 5 <= v <= 600:
            raise serializers.ValidationError('Duration must be between 5 and 600 minutes.')
        return v

    def validate_participants(self, people):
        inactive = [p.full_name for p in people if p.employment_status != 'ACTIVE']
        if inactive:
            raise serializers.ValidationError(f'Not active: {", ".join(inactive)}.')
        return people
