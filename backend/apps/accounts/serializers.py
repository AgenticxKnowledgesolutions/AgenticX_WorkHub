from rest_framework import serializers
from .models import User, DynamicRole

class UserSerializer(serializers.ModelSerializer):
    employee_profile = serializers.SerializerMethodField()
    role_label = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ['id', 'username', 'email', 'first_name', 'last_name', 'role', 'phone', 'is_active_employee', 'employee_profile', 'role_label']
        read_only_fields = ['id']

    def get_role_label(self, obj):
        return obj.role_name()

    def get_employee_profile(self, obj):
        if hasattr(obj, 'employee'):
            emp = obj.employee
            return {
                'id': emp.id,
                'employee_id': emp.employee_id,
                'full_name': emp.full_name,
                'department': emp.department.name if emp.department else None,
                'designation': emp.designation.title if emp.designation else None,
                'status': emp.employment_status,
            }
        return None

class DynamicRoleSerializer(serializers.ModelSerializer):
    class Meta:
        model = DynamicRole
        fields = '__all__'

