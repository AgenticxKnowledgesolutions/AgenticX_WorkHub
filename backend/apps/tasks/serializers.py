from rest_framework import serializers
from .models import Task, TaskComment, TaskStatusHistory
from apps.employees.serializers import EmployeeSerializer

class TaskCommentSerializer(serializers.ModelSerializer):
    author_name = serializers.CharField(source='author.get_full_name', read_only=True)
    author_email = serializers.CharField(source='author.email', read_only=True)

    class Meta:
        model = TaskComment
        fields = '__all__'

class TaskStatusHistorySerializer(serializers.ModelSerializer):
    changed_by_name = serializers.CharField(source='changed_by.get_full_name', read_only=True)

    class Meta:
        model = TaskStatusHistory
        fields = '__all__'

class TaskSerializer(serializers.ModelSerializer):
    creator_name = serializers.CharField(source='created_by.full_name', read_only=True)
    assignees_detail = EmployeeSerializer(source='assignees', many=True, read_only=True)
    comments = TaskCommentSerializer(many=True, read_only=True)
    history = TaskStatusHistorySerializer(many=True, read_only=True)
    # What the logged-in person may do with this task (the server decides; the screen only shows buttons).
    my_permissions = serializers.SerializerMethodField()

    class Meta:
        model = Task
        fields = '__all__'
        # Set by the server: code is generated, creator is the logged-in person,
        # status only changes through the workflow buttons.
        read_only_fields = ['task_code', 'created_by', 'status', 'completed_at']

    def validate_due_date(self, v):
        # Owner "fix all logical gap" (21 Dec 2026): a new due date can't be in the past.
        from django.utils import timezone
        old = getattr(self.instance, 'due_date', None)
        if v and v < timezone.localdate() and v != old:
            raise serializers.ValidationError('The due date cannot be in the past.')
        return v

    def get_my_permissions(self, obj):
        from .views import can_manage_task, can_delete_task, can_review_task, can_cancel_task, is_assignee, _self_given
        request = self.context.get('request')
        if not request or not request.user.is_authenticated:
            return {}
        manage = can_manage_task(request.user, obj)
        assignee = is_assignee(request.user, obj)
        reviewer = ''
        if not obj.is_personal and _self_given(obj) and obj.created_by and obj.created_by.user_id:
            reviewer = {'director': 'the Admin', 'manager': 'the Director'}.get(obj.created_by.user.role, '')
        return {
            'is_assignee': assignee,
            'can_manage': manage,
            'can_approve': can_review_task(request.user, obj),
            'can_mark_done': obj.is_personal and assignee,
            'can_edit': manage and obj.status not in ('COMPLETED', 'CANCELLED')
                        and not (assignee and obj.status == 'SUBMITTED_FOR_REVIEW'),
            'reviewed_by': reviewer,     # "the Admin" / "the Director" for a task given to yourself
            'can_comment': manage or assignee or can_review_task(request.user, obj),
            'can_cancel': not obj.is_personal and obj.status not in ('COMPLETED', 'CANCELLED') and can_cancel_task(request.user, obj),
            'can_delete': can_delete_task(request.user, obj),
        }

