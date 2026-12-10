from rest_framework import serializers
from .models import LeaveType, LeaveBalance, LeaveRequest, CompOffCredit, WFHRequest

class LeaveTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = LeaveType
        fields = '__all__'

class LeaveBalanceSerializer(serializers.ModelSerializer):
    leave_type_name = serializers.CharField(source='leave_type.name', read_only=True)
    leave_type_code = serializers.CharField(source='leave_type.code', read_only=True)
    remaining_days = serializers.FloatField(read_only=True)

    class Meta:
        model = LeaveBalance
        fields = '__all__'

class LeaveRequestSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source='employee.full_name', read_only=True)
    employee_id_code = serializers.CharField(source='employee.employee_id', read_only=True)
    leave_type_name = serializers.CharField(source='leave_type.name', read_only=True)
    leave_type_code = serializers.CharField(source='leave_type.code', read_only=True)
    reviewed_by_name = serializers.CharField(source='reviewed_by.get_full_name', read_only=True)
    lop_days = serializers.SerializerMethodField()
    comp_days = serializers.SerializerMethodField()
    half_day_label = serializers.CharField(source='get_half_day_display', read_only=True)

    def get_lop_days(self, obj):
        revoked = set(obj.revoked_dates or [])
        n = len([d for d in (obj.lop_dates or []) if d not in revoked])
        return n * (0.5 if obj.half_day else 1)

    def get_comp_days(self, obj):
        revoked = set(obj.revoked_dates or [])
        n = len([d for d in (obj.comp_dates or []) if d not in revoked])
        return n * (0.5 if obj.half_day else 1)

    class Meta:
        model = LeaveRequest
        fields = '__all__'
        # Set by the server, never by the person applying.
        read_only_fields = ['employee', 'total_days', 'status', 'reviewed_by',
                            'review_remarks', 'affected_classes_count',
                            'revoked_dates', 'revoked_days', 'revoke_notes', 'lop_dates', 'comp_dates', 'auto_marked']



class CompOffCreditSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source='employee.full_name', read_only=True)
    employee_id_code = serializers.CharField(source='employee.employee_id', read_only=True)
    granted_by_name = serializers.SerializerMethodField()

    class Meta:
        model = CompOffCredit
        fields = ['id', 'employee', 'employee_name', 'employee_id_code', 'earned_on', 'reason',
                  'granted_by_name', 'created_at']

    def get_granted_by_name(self, obj):
        u = obj.granted_by
        if not u:
            return ''
        emp = getattr(u, 'employee', None)
        return emp.full_name if emp else (u.get_full_name() or u.email)


class WFHRequestSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source='employee.full_name', read_only=True)
    employee_id_code = serializers.CharField(source='employee.employee_id', read_only=True)
    reviewed_by_name = serializers.SerializerMethodField()

    class Meta:
        model = WFHRequest
        fields = '__all__'
        read_only_fields = ['employee', 'total_days', 'status', 'reviewed_by', 'review_remarks']

    def get_reviewed_by_name(self, obj):
        u = obj.reviewed_by
        if not u:
            return ''
        emp = getattr(u, 'employee', None)
        return emp.full_name if emp else (u.get_full_name() or u.email)
