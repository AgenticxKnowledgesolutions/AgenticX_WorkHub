import re

from rest_framework import serializers

from apps.accounts.models import User
from .models import CustomRole, Department, Designation, Employee

# Visible only to Director/Admin (requirement 4.2.6). Everyone else gets a basic directory entry.
SENSITIVE_FIELDS = ('phone', 'emergency_contact_name', 'emergency_contact_phone', 'blood_group', 'date_of_joining', 'bio', 'skills', 'reporting_manager',
                    'reporting_manager_name', 'employment_status', 'last_working_day', 'created_at', 'updated_at', 'login_status')

ROLE_LABELS = dict(User.ROLE_CHOICES)


def _auto_code(prefix, text, model):
    """Short unique code from a name, e.g. 'Python Trainer' -> 'DES-PYTHON-TRAINER'."""
    base = f"{prefix}-{re.sub(r'[^A-Z0-9]+', '-', text.upper()).strip('-')}"[:17].rstrip('-')
    code, n = base, 2
    while model.objects.filter(code=code).exists():
        code = f'{base[:15]}-{n}'
        n += 1
    return code


class DepartmentSerializer(serializers.ModelSerializer):
    employee_count = serializers.IntegerField(source='employees.count', read_only=True)
    code = serializers.CharField(max_length=20, required=False, allow_blank=True)

    class Meta:
        model = Department
        fields = '__all__'

    def validate_name(self, v):
        v = ' '.join((v or '').split())
        if not v:
            raise serializers.ValidationError('Please enter a department name.')
        qs = Department.objects.filter(name__iexact=v)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError('This department already exists.')
        return v

    def create(self, data):
        if not data.get('code'):
            data['code'] = _auto_code('DEPT', data['name'], Department)
        return super().create(data)


class DesignationSerializer(serializers.ModelSerializer):
    """Job titles, e.g. 'Python Trainer', 'AI/ML Trainer'. The Director can add new ones from the employee form."""
    department_name = serializers.CharField(source='department.name', read_only=True)
    code = serializers.CharField(max_length=20, required=False, allow_blank=True)

    class Meta:
        model = Designation
        fields = '__all__'

    def validate_title(self, v):
        v = ' '.join((v or '').split())
        if not v:
            raise serializers.ValidationError('Please enter a designation.')
        qs = Designation.objects.filter(title__iexact=v)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError('This designation already exists. Choose it from the list.')
        return v

    def create(self, data):
        if not data.get('code'):
            data['code'] = _auto_code('DES', data['title'], Designation)
        return super().create(data)


class CustomRoleSerializer(serializers.ModelSerializer):
    base_role_label = serializers.CharField(source='get_base_role_display', read_only=True)

    class Meta:
        model = CustomRole
        fields = ['id', 'name', 'base_role', 'base_role_label', 'is_active', 'created_at']
        read_only_fields = ['created_at']

    def validate_name(self, v):
        v = ' '.join((v or '').split())
        if len(v) < 2:
            raise serializers.ValidationError('Please enter the role name.')
        if v.lower() in {str(label).lower() for _code, label in User.ROLE_CHOICES} | {c for c, _l in User.ROLE_CHOICES}:
            raise serializers.ValidationError('This is already a built-in role. Choose it from the list.')
        qs = CustomRole.objects.filter(name__iexact=v)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError('This role already exists. Choose it from the list.')
        return v


class EmployeeSerializer(serializers.ModelSerializer):
    department_name = serializers.CharField(source='department.name', read_only=True)
    designation_title = serializers.CharField(source='designation.title', read_only=True)
    reporting_manager_name = serializers.CharField(source='reporting_manager.full_name', read_only=True)
    user_role = serializers.CharField(source='user.role', read_only=True)
    role_label = serializers.SerializerMethodField()
    login_status = serializers.SerializerMethodField()
    # Write-only: the login role chosen by the Director on the Add/Edit form.
    role = serializers.ChoiceField(choices=User.ROLE_CHOICES, write_only=True, required=False)
    employee_id = serializers.CharField(max_length=30, required=False, allow_blank=True)

    class Meta:
        model = Employee
        fields = '__all__'
        read_only_fields = ['user', 'created_at', 'updated_at']

    def get_role_label(self, obj):
        return obj.user.role_name() if obj.user else ''   # an added role's name (18 Dec 2026) or the built-in label

    def get_login_status(self, obj):
        u = obj.user
        if not u:
            return 'No login'
        if not u.is_active or not u.is_active_employee:
            return 'Blocked'
        return 'Active' if u.has_usable_password() else 'Invite sent (password not set)'

    def to_representation(self, obj):
        data = super().to_representation(obj)
        request = self.context.get('request')
        user = getattr(request, 'user', None)
        sees_all = user and (user.is_superuser or getattr(user, 'role', None) in ('director', 'admin'))
        # The Admin's private details are hidden from the Director (owner, 9 Dec 2026).
        if sees_all and getattr(user, 'role', None) == 'director' and not user.is_superuser                 and obj.user and obj.user.role == 'admin':
            sees_all = False
        is_self = user and obj.user_id == getattr(user, 'id', None)
        if not sees_all and not is_self:
            for f in SENSITIVE_FIELDS:
                data.pop(f, None)
        return data

    # ---------- validation ----------
    def validate_full_name(self, v):
        v = ' '.join((v or '').split())
        if len(v) < 2:
            raise serializers.ValidationError('Please enter the full name.')
        return v

    def validate_email(self, v):
        v = (v or '').strip().lower()
        emp_qs = Employee.objects.filter(email__iexact=v)
        user_qs = User.objects.filter(email__iexact=v)
        if self.instance:
            emp_qs = emp_qs.exclude(pk=self.instance.pk)
            if self.instance.user_id:
                user_qs = user_qs.exclude(pk=self.instance.user_id)
        if emp_qs.exists() or user_qs.exists():
            raise serializers.ValidationError('This email is already used by another employee.')
        return v

    def validate_phone(self, v):
        v = (v or '').strip()
        if v and not re.fullmatch(r'\+?[0-9][0-9 \-]{8,15}', v):
            raise serializers.ValidationError('Enter a valid phone number (digits, optional +, 9-16 characters).')
        return v

    def validate_employee_id(self, v):
        v = (v or '').strip().upper().replace(' ', '')
        if not v:
            return v
        # Only the number typed (e.g. "2006" or "02006"): add the fixed AKSKL prefix.
        if v.isdigit():
            if len(v) > 5:
                raise serializers.ValidationError('Use up to 5 digits after AKSKL, e.g. 02006.')
            v = f'AKSKL{int(v):05d}'
        elif v.startswith('AKSKL') and not re.fullmatch(r'AKSKL\d{5}', v):
            raise serializers.ValidationError('Employee ID must be AKSKL followed by 5 digits, e.g. AKSKL02006.')
        qs = Employee.objects.filter(employee_id__iexact=v)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError('This Employee ID is already used.')
        return v

    def validate_emergency_contact_phone(self, v):
        v = (v or '').strip()
        if v and not re.fullmatch(r'\+?[0-9][0-9 \-]{8,15}', v):
            raise serializers.ValidationError('Enter a valid phone number (digits, optional +, 9-16 characters).')
        return v

    def validate(self, attrs):
        if not self.instance and not attrs.get('role'):
            raise serializers.ValidationError({'role': 'Please choose a role.'})
        # Emergency contact name and number are mandatory (owner, 28 Nov 2026) when adding an employee
        # and whenever the full employee form is saved (it always sends full_name).
        if not self.instance or 'full_name' in self.initial_data:
            errors = {}
            for field, msg in (('emergency_contact_name', 'Please enter the emergency contact name.'),
                               ('emergency_contact_phone', 'Please enter the emergency contact number.')):
                value = attrs.get(field, getattr(self.instance, field, '') if self.instance else '')
                if not (value or '').strip():
                    errors[field] = msg
            if errors:
                raise serializers.ValidationError(errors)
        if 'emergency_contact_name' in attrs:
            attrs['emergency_contact_name'] = ' '.join(attrs['emergency_contact_name'].split())
        start = attrs.get('work_start', getattr(self.instance, 'work_start', None))
        end = attrs.get('work_end', getattr(self.instance, 'work_end', None))
        if start and end and end <= start:
            raise serializers.ValidationError({'work_end': 'Out time must be after the In time.'})
        mgr = attrs.get('reporting_manager')
        if mgr and self.instance and mgr.pk == self.instance.pk:
            raise serializers.ValidationError({'reporting_manager': 'An employee cannot report to themselves.'})
        return attrs
