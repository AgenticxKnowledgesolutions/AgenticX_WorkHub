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

    def get_my_permissions(self, obj):
        from .views import can_manage_task, can_delete_task, is_assignee
        request = self.context.get('request')
        if not request or not request.user.is_authenticated:
            return {}
        manage = can_manage_task(request.user, obj)
        assignee = is_assignee(request.user, obj)
        return {
            'is_assignee': assignee,
            'can_manage': manage,
            'can_approve': manage and not assignee,
            'can_comment': manage or assignee,
            'can_delete': can_delete_task(request.user, obj),
        }

