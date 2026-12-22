import re

from rest_framework import serializers

from apps.accounts.models import User
from .models import CustomRole, Department, Designation, Employee

# Visible only to Director/Admin (requirement 4.2.6). Everyone else gets a basic directory entry.
SENSITIVE_FIELDS = ('phone', 'emergency_contact_name', 'emergency_contact_phone', 'blood_group', 'date_of_joining', 'bio', 'skills', 'reporting_manager',
                    'reporting_manager_name', 'employment_status', 'last_working_day', 'created_at', 'updated_at', 'login_status')

ROLE_LABELS = dict(User.ROLE_CHOICES)


def _already(qs, what, name):
    """'Already exists' message; for a hidden one, says how to bring it back (owner, 21 Dec 2026)."""
    existing = qs.first()
    if existing is not None and not existing.is_active:
        return f'"{name}" already exists but is hidden. Show it again from People → Manage lists, then choose it.'
    return f'This {what} already exists. Choose it from the list.'


def _plain_name(text):
    """'Rahul (Brother)' -> 'rahul'; spaces, dots and case ignored."""
    return re.sub(r'[\s.]+', ' ', re.sub(r'\(.*?\)', '', text or '')).strip().lower()


def _last_digits(text):
    digits = re.sub(r'\D', '', text or '')
    return digits[-10:] if len(digits) >= 9 else ''


def own_details_as_emergency(full_name, phone, ec_name, ec_phone):
    """Errors when the employee's own name or number is given as their emergency contact."""
    errors = {}
    if _plain_name(ec_name) and _plain_name(ec_name) == _plain_name(full_name):
        errors['emergency_contact_name'] = "This is the employee's own name. The emergency contact must be someone else (e.g. a family member)."
    if _last_digits(ec_phone) and _last_digits(ec_phone) == _last_digits(phone):
        errors['emergency_contact_phone'] = "This is the employee's own phone number. Please give a different person's number."
    return errors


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
            raise serializers.ValidationError(_already(qs, 'department', v))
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
            raise serializers.ValidationError(_already(qs, 'designation', v))
        return v

    def validate_department(self, dept):
        # Owner "fix all logical gap" (21 Dec 2026): moving a job title to a department must not leave
        # people with it in another department. "Any department" (empty) is always fine.
        if dept and self.instance is not None and self.instance.department_id != dept.pk:
            clash = Employee.objects.filter(designation=self.instance).exclude(department=dept).exclude(department__isnull=True)
            if clash.exists():
                names = ', '.join(clash.order_by('full_name').values_list('full_name', flat=True)[:5])
                raise serializers.ValidationError(
                    f'{clash.count()} person(s) with this designation are in another department ({names}). '
                    f'Change their department first, or keep this designation for "Any department".')
        return dept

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
            raise serializers.ValidationError(_already(qs, 'role', v))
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
        # The emergency contact must be someone else (owner, 18 Dec 2026): not the employee's own name or number.
        if {'full_name', 'phone', 'emergency_contact_name', 'emergency_contact_phone'} & set(attrs):
            errors = own_details_as_emergency(
                attrs.get('full_name', getattr(self.instance, 'full_name', '')),
                attrs.get('phone', getattr(self.instance, 'phone', '')),
                attrs.get('emergency_contact_name', getattr(self.instance, 'emergency_contact_name', '')),
                attrs.get('emergency_contact_phone', getattr(self.instance, 'emergency_contact_phone', '')))
            if errors:
                raise serializers.ValidationError(errors)
        # Hidden items (Manage lists > "Hide from list") are not given to anyone new; a person who
        # already has one keeps it (owner, 21 Dec 2026: "fix all gap").
        hidden = {}
        for field, what in (('department', 'department'), ('designation', 'designation'), ('custom_role', 'role')):
            item = attrs.get(field)
            if item is not None and not item.is_active and getattr(self.instance, f'{field}_id', None) != item.pk:
                hidden[field if field != 'custom_role' else 'role'] = (
                    f'"{getattr(item, "title", None) or item.name}" is hidden from the list. Show it again from People → Manage lists, or choose another {what}.')
        if hidden:
            raise serializers.ValidationError(hidden)
        # A designation that belongs to a department fits only that department (checked when either changes).
        changed = [f for f in ('department', 'designation')
                   if f in attrs and getattr(attrs[f], 'pk', None) != getattr(self.instance, f'{f}_id', None)]
        if changed:   # the full form always sends both: old records are only checked when one really changes
            dept = attrs.get('department', getattr(self.instance, 'department', None))
            des = attrs.get('designation', getattr(self.instance, 'designation', None))
            if dept and des and des.department_id and des.department_id != dept.pk:
                raise serializers.ValidationError({'designation': f'"{des.title}" belongs to the {des.department.name} '
                                                                  f'department. Choose a designation of {dept.name}.'})
        start =attrs.get('work_start', getattr(self.instance, 'work_start', None))
        end = attrs.get('work_end', getattr(self.instance, 'work_end', None))
        if start and end and end <= start:
            raise serializers.ValidationError({'work_end': 'Out time must be after the In time.'})
        mgr = attrs.get('reporting_manager')
        if mgr and self.instance and mgr.pk == self.instance.pk:
            raise serializers.ValidationError({'reporting_manager': 'An employee cannot report to themselves.'})
        if mgr and mgr.employment_status != 'ACTIVE' and getattr(self.instance, 'reporting_manager_id', None) != mgr.pk:
            # 22 Dec 2026 gap fix: a new "Reports to" must be someone still working here.
            raise serializers.ValidationError({'reporting_manager': f'{mgr.full_name} is no longer active. Choose someone else.'})
        return attrs
