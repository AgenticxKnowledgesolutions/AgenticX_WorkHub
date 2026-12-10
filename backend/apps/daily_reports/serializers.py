from rest_framework import serializers
from .models import DailyReport


class DailyReportSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source='employee.full_name', read_only=True)
    employee_id_code = serializers.CharField(source='employee.employee_id', read_only=True)
    department_name = serializers.CharField(source='employee.department.name', read_only=True)
    designation_title = serializers.CharField(source='employee.designation.title', read_only=True)
    reviewed_by_name = serializers.SerializerMethodField()
    employee_role = serializers.CharField(source='employee.user.role', read_only=True, default='')

    class Meta:
        model = DailyReport
        fields = '__all__'
        # Set by the server: who submits (the logged-in person), the date (today) and the Director's review.
        read_only_fields = ['employee', 'report_date', 'reviewed_by', 'reviewed_at', 'review_comment',
                            'submitted_at', 'updated_at']

    def get_reviewed_by_name(self, obj):
        u = obj.reviewed_by
        if not u:
            return ''
        emp = getattr(u, 'employee', None)
        return emp.full_name if emp else (u.get_full_name() or u.email)

    def validate_completed_work(self, v):
        v = (v or '').strip()
        if not v:
            raise serializers.ValidationError('Please write the work you completed today.')
        return v
