from rest_framework import serializers
from .models import Holiday, AttendanceRecord, OfficeLocation

class AttendanceRecordSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source='employee.full_name', read_only=True)
    employee_id_code = serializers.CharField(source='employee.employee_id', read_only=True)
    department_name = serializers.CharField(source='employee.department.name', read_only=True)
    check_in_office_name = serializers.CharField(source='check_in_office.name', read_only=True, default='')
    no_checkin_lop = serializers.SerializerMethodField()

    class Meta:
        model = AttendanceRecord
        fields = '__all__'

    def get_no_checkin_lop(self, obj):
        """The automatic 'no check-in' Loss of Pay for this day, if any: {id, half_day}."""
        cache = self.context.setdefault('_auto_lop', {}) if isinstance(self.context, dict) else {}
        key = obj.employee_id
        if key not in cache:
            from apps.leave.models import LeaveRequest
            found = {}
            for lv in LeaveRequest.objects.filter(employee_id=key, status='APPROVED', auto_marked=True):
                for iso in lv.lop_dates or []:
                    if iso not in (lv.revoked_dates or []):
                        found[iso] = {'id': lv.id, 'half_day': lv.half_day}
            cache[key] = found
        return cache[key].get(obj.date.isoformat() if hasattr(obj.date, 'isoformat') else str(obj.date))



class OfficeLocationSerializer(serializers.ModelSerializer):
    updated_by_name = serializers.SerializerMethodField()

    class Meta:
        model = OfficeLocation
        fields = ['id', 'name', 'latitude', 'longitude', 'radius_m', 'is_active', 'updated_at', 'updated_by_name']

    def get_updated_by_name(self, obj):
        u = obj.updated_by
        if not u:
            return ''
        emp = getattr(u, 'employee', None)
        return emp.full_name if emp else (u.get_full_name() or u.email)

    def validate_radius_m(self, v):
        if not 30 <= v <= 2000:
            raise serializers.ValidationError('Use a distance between 30 and 2000 metres.')
        return v

    def validate(self, attrs):
        lat = attrs.get('latitude', getattr(self.instance, 'latitude', None))
        lng = attrs.get('longitude', getattr(self.instance, 'longitude', None))
        if lat is None or not -90 <= lat <= 90 or lng is None or not -180 <= lng <= 180:
            raise serializers.ValidationError('Enter a valid latitude and longitude.')
        return attrs


class HolidaySerializer(serializers.ModelSerializer):
    kind_label = serializers.CharField(source='get_kind_display', read_only=True)

    class Meta:
        model = Holiday
        fields = ['id', 'date', 'name', 'kind', 'kind_label']
        extra_kwargs = {'date': {'validators': []}}  # days already a holiday are skipped by the view (ranges)

    def validate_name(self, v):
        v = (v or '').strip()
        if not v:
            raise serializers.ValidationError('Please give the holiday a name.')
        return v

    def validate_date(self, d):
        return d
