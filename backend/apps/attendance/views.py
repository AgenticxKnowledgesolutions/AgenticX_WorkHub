from rest_framework import viewsets, permissions
from rest_framework.decorators import action
from rest_framework.response import Response
from django.utils import timezone
from datetime import datetime, time, timedelta
from decimal import Decimal
from .models import AttendanceRecord, OfficeLocation, Holiday, AppSetting
from .serializers import AttendanceRecordSerializer, OfficeLocationSerializer, HolidaySerializer
from . import geo
from apps.accounts.permissions import is_director_or_admin, get_employee, IsDirectorOrAdmin, hide_admin_attendance
from rest_framework.pagination import PageNumberPagination
from apps.accounts.timefmt import ampm


class AttendancePagination(PageNumberPagination):
    """A whole month of the register fits in one page (?page_size=, max 2000)."""
    page_size = 50
    page_size_query_param = 'page_size'
    max_page_size = 2000

# Office rules: each employee has their own working hours (Employee.work_start/work_end, default
# 9:30-17:00; owner, 5 Dec 2026). Late = check-in after their start (no grace); left early = check-out
# before their end; half day = under 4 hours worked (for a shift shorter than 7 hours: under half the shift).
OFFICE_START = time(9, 30)
OFFICE_END = time(17, 0)
HALF_DAY_BELOW_HOURS = Decimal('4.00')


def is_free_role(employee):
    """Owner, 16 Dec 2026: attendance rules (office location, WFH request, late, left early, half day)
    apply to staff only, not to the Director or Admin."""
    user = getattr(employee, 'user', None)
    return bool(user and user.role in ('director', 'admin'))


def _mins(t):
    return t.hour * 60 + t.minute


def half_day_below(start, end):
    """Hours under which a day counts as a half day for this shift."""
    if not start or not end:
        return HALF_DAY_BELOW_HOURS
    shift = Decimal(_mins(end) - _mins(start)) / 60
    if shift >= 7:
        return HALF_DAY_BELOW_HOURS          # normal day: the owner's 4-hour rule
    return (shift / 2).quantize(Decimal('0.01'))   # short shift: under half of it


def apply_check_out(record, out_t):
    """Work out hours, left early and half day from the check-out time (used by check-out and corrections)."""
    secs = (datetime.combine(record.date, out_t) - datetime.combine(record.date, record.check_in_time)).total_seconds()
    record.total_hours = max(Decimal('0.00'), Decimal(str(round(secs / 3600, 2))))
    end = record.shift_end or OFFICE_END
    early = _mins(end) - _mins(out_t)
    from apps.leave.models import LeaveRequest
    if LeaveRequest.objects.filter(employee=record.employee, status='APPROVED', half_day='SECOND',
                                   start_date=record.date).exists():
        early = 0  # approved afternoon half-day leave: leaving early is expected
    if is_free_role(record.employee):
        record.left_early, record.early_minutes = False, 0   # owner, 16 Dec 2026: rules are for staff only
        return False
    record.left_early = early > 0
    record.early_minutes = max(0, early)
    return record.total_hours < half_day_below(record.shift_start or OFFICE_START, end)


class AttendanceViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Director/Admin: see the full attendance register and make corrections.
    Everyone else: check in / check out for themselves and see only their own records.
    Records are never created or edited directly; only through check-in/out and corrections.
    """
    serializer_class = AttendanceRecordSerializer
    permission_classes = [permissions.IsAuthenticated]
    pagination_class = AttendancePagination

    def get_queryset(self):
        qs = AttendanceRecord.objects.select_related('employee', 'employee__department').all()
        user = self.request.user
        qs = hide_admin_attendance(user, qs)
        if not is_director_or_admin(user):
            employee = get_employee(user)
            if employee is None:
                return qs.none()
            qs = qs.filter(employee=employee)

        date_param = self.request.query_params.get('date')
        month_param = self.request.query_params.get('month')  # YYYY-MM
        employee_param = self.request.query_params.get('employee')

        if date_param:
            qs = qs.filter(date=date_param)
        elif month_param:
            parts = month_param.split('-')
            if len(parts) == 2:
                qs = qs.filter(date__year=parts[0], date__month=parts[1])
        if employee_param:
            qs = qs.filter(employee_id=employee_param)

        return qs

    def _own_employee(self, request):
        # Attendance is always recorded for the logged-in person only.
        return get_employee(request.user)

    @action(detail=False, methods=['post'], url_path='check-in')
    def check_in(self, request):
        employee = self._own_employee(request)
        if employee is None:
            return Response({'detail': 'Your login is not linked to an employee profile. Contact Admin.'}, status=400)

        is_wfh = str(request.data.get('is_wfh', False)).lower() in ('true', '1', 'yes')
        # Owner, 16 Dec 2026: check-in rules (office location, WFH request, late) are for staff only.
        free = is_free_role(employee)
        today = timezone.localdate()
        now = timezone.localtime()
        current_time = now.time().replace(microsecond=0)

        existing = AttendanceRecord.objects.filter(employee=employee, date=today).first()
        if existing and existing.check_in_time:
            return Response({'detail': 'You have already checked in today.'}, status=400)
        revoke_today = None
        if existing and existing.status in ('ABSENT', 'LEAVE'):
            # Marked Loss of Pay for no check-in (after 5 PM) but checking in now: remove it.
            from .no_checkin import undo_for_checkin
            if undo_for_checkin(employee, today, request.user):
                existing = AttendanceRecord.objects.filter(employee=employee, date=today).first()
        if existing and existing.status == 'LEAVE':
            # Owner, 28 Nov 2026: someone on approved leave who comes to work may check in;
            # today's leave is then revoked and returned to their balance.
            if str(request.data.get('revoke_leave', '')).lower() not in ('true', '1', 'yes'):
                return Response({'detail': 'You are on approved leave today. If you have come to work, choose '
                                           '"I came to work" and today\'s leave will be returned to your balance.',
                                 'code': 'on_leave'}, status=400)
            from apps.leave.models import LeaveRequest
            revoke_today = next((lv for lv in LeaveRequest.objects.filter(employee=employee, status='APPROVED',
                                                                          start_date__lte=today, end_date__gte=today)
                                 if today.isoformat() not in (lv.revoked_dates or [])), None)

        # WFH (owner, 1 Dec 2026): only on a day with a work-from-home request (applied earlier or today).
        if is_wfh and not free:
            from apps.leave.models import WFHRequest
            wfh_today = WFHRequest.objects.filter(employee=employee, start_date__lte=today, end_date__gte=today)
            if not wfh_today.filter(status__in=['PENDING', 'APPROVED']).exists():
                rejected = wfh_today.filter(status='REJECTED').exists()
                if rejected:
                    msg = 'Your work-from-home request for today was not approved. Please check in from the office.'
                else:
                    # Owner, 18 Dec 2026: WFH must be requested before the day starts, not at check-in time.
                    from apps.leave.rules import wfh_today_deadline, WFH_NOTICE_MINUTES
                    deadline = wfh_today_deadline(employee)
                    if now.time() <= deadline:
                        msg = (f'You have no work-from-home request for today. Apply for it first (by {ampm(deadline)}, '
                               f'{WFH_NOTICE_MINUTES} minutes before your start time), then check in.')
                    else:
                        msg = (f'You have no work-from-home request for today. It had to be applied by {ampm(deadline)} '
                               f'({WFH_NOTICE_MINUTES} minutes before your start time). Please check in from the office, '
                               'or speak to the Director/Admin.')
                return Response({'detail': msg, 'code': 'wfh_rejected' if rejected else 'wfh_not_requested'}, status=400)

        # Trusted attendance (27 Nov 2026): office check-in only from inside the office area.
        loc = geo.read_location(request.data)
        office, distance, verified = None, None, False
        if loc:
            office, distance = geo.nearest_office(loc[0], loc[1])
        if free:
            verified = bool(not is_wfh and office and geo.is_inside(office, distance, loc[2]))
        elif not is_wfh and OfficeLocation.objects.filter(is_active=True).exists():
            if not loc:
                return Response({'detail': 'Your location is needed to check in at the office. Allow location access '
                                           'in your browser and try again, or choose Work From Home.',
                                 'code': 'location_required'}, status=400)
            if loc[2] > geo.MAX_ACCURACY_M:
                return Response({'detail': f'Your location is not precise enough (about +/-{loc[2]} m). Turn on '
                                           'location/GPS or Wi-Fi, or check in from your phone.',
                                 'code': 'location_inaccurate'}, status=400)
            if not geo.is_inside(office, distance, loc[2]):
                away = int(round(distance))
                where = f'{away / 1000:.1f} km' if away >= 1000 else f'{away} m'
                return Response({'detail': f'You are about {where} from {office.name}. Office check-in works only '
                                           f'within {office.radius_m} m of the office. If you are working from home, '
                                           'choose Work From Home.',
                                 'code': 'outside_office', 'distance_m': away}, status=403)
            verified = True

        if revoke_today is not None:
            from django.db import transaction
            from apps.leave.views import revoke_leave_days
            with transaction.atomic():
                revoke_leave_days(revoke_today, [today.isoformat()], request.user, 'Came to work (checked in).')
            existing = AttendanceRecord.objects.filter(employee=employee, date=today).first()
            from apps.notifications.services import notify, leaders
            notify(leaders('director', 'admin'), f'Came in on leave: {employee.full_name}',
                   f"Checked in on an approved leave day. Today's {revoke_today.leave_type.name} was returned to their balance.",
                   'LEAVE', '/leave')

        record = existing or AttendanceRecord(employee=employee, date=today)
        record.check_in_time = current_time
        record.status = 'WFH' if is_wfh else 'PRESENT'
        if loc:
            record.check_in_latitude, record.check_in_longitude, record.check_in_accuracy_m = loc
            record.check_in_distance_m = int(round(distance)) if distance is not None else None
            record.check_in_office = office
        record.check_in_verified = verified

        # Late = any check-in after the person's own start time (no grace period).
        record.shift_start = employee.work_start or OFFICE_START
        record.shift_end = employee.work_end or OFFICE_END
        late_by = _mins(current_time) - _mins(record.shift_start)
        from apps.leave.models import LeaveRequest
        if LeaveRequest.objects.filter(employee=employee, status='APPROVED', half_day='FIRST',
                                       start_date=today).exists():
            late_by = 0  # approved morning half-day leave: coming in later is expected
        if free:
            late_by = 0  # Director/Admin are never marked late (owner, 16 Dec 2026)
        record.is_late = late_by > 0
        record.late_minutes = max(0, late_by)

        record.save()
        return Response(AttendanceRecordSerializer(record).data)

    @action(detail=False, methods=['post'], url_path='check-out')
    def check_out(self, request):
        employee = self._own_employee(request)
        if employee is None:
            return Response({'detail': 'Your login is not linked to an employee profile. Contact Admin.'}, status=400)

        today = timezone.localdate()
        current_time = timezone.localtime().time().replace(microsecond=0)

        record = AttendanceRecord.objects.filter(employee=employee, date=today).first()
        if record is None or not record.check_in_time:
            return Response({'detail': 'Please check in first.'}, status=400)
        if record.check_out_time:
            return Response({'detail': 'You have already checked out today.'}, status=400)

        record.check_out_time = current_time
        loc = geo.read_location(request.data)
        if loc:
            record.check_out_latitude, record.check_out_longitude, record.check_out_accuracy_m = loc
            _, distance = geo.nearest_office(loc[0], loc[1])
            record.check_out_distance_m = int(round(distance)) if distance is not None else None
        if apply_check_out(record, current_time):
            record.status = 'HALF_DAY'

        record.save()
        return Response(AttendanceRecordSerializer(record).data)

    @action(detail=False, methods=['get'], url_path='today')
    def today(self, request):
        """My attendance today, and whether office check-in needs a location (for the Punch button)."""
        employee = self._own_employee(request)
        record = AttendanceRecord.objects.filter(employee=employee, date=timezone.localdate()).first() if employee else None
        offices = list(OfficeLocation.objects.filter(is_active=True).values('name', 'radius_m'))
        wfh = None
        if employee:
            from apps.leave.models import WFHRequest
            from apps.leave.rules import wfh_today_deadline
            today = timezone.localdate()
            req = (WFHRequest.objects.filter(employee=employee, start_date__lte=today, end_date__gte=today)
                   .exclude(status='CANCELLED').order_by('-created_at').first())
            deadline = wfh_today_deadline(employee)
            wfh = {'free': is_free_role(employee), 'request_status': req.status if req else None,
                   'apply_by': deadline.strftime('%H:%M'),
                   'can_apply_today': bool(not (record and record.check_in_time) and not req
                                           and timezone.localtime().time() <= deadline)}
        return Response({
            'wfh': wfh,
            'record': AttendanceRecordSerializer(record).data if record else None,
            'work_hours': {'start': (employee.work_start or OFFICE_START).strftime('%H:%M'),
                           'end': (employee.work_end or OFFICE_END).strftime('%H:%M')} if employee else None,
            'office_check_required': bool(offices),
            'offices': offices,
        })

    @action(detail=False, methods=['get'], url_path='calendar')
    def calendar(self, request):
        """?month=YYYY-MM&employee=<id>. Director/Admin: anyone; others: only themselves."""
        from apps.employees.models import Employee
        me = get_employee(request.user)
        emp_id = request.query_params.get('employee')
        if emp_id and is_director_or_admin(request.user):
            employee = hide_admin_attendance(request.user, Employee.objects.filter(pk=emp_id), path='').first()
        else:
            employee = me
        if employee is None:
            return Response({'detail': 'Employee not found.'}, status=404)
        try:
            y, m = (int(x) for x in (request.query_params.get('month') or timezone.localdate().strftime('%Y-%m')).split('-'))
            assert 1 <= m <= 12 and 2000 <= y <= 2100
        except (ValueError, AssertionError):
            return Response({'detail': 'Month must look like 2026-12.'}, status=400)
        return Response(month_calendar(employee, y, m))

    @action(detail=False, methods=['post'], url_path='mark-no-checkin', permission_classes=[IsDirectorOrAdmin])
    def mark_no_checkin(self, request):
        """Owner, 16 Dec 2026: Director/Admin mark a day with no check-in as Loss of Pay.
        {employee, date, reason}. The Director can't mark themselves or the Admin."""
        from apps.employees.models import Employee
        from .no_checkin import mark_by_hand
        reason = (request.data.get('reason') or '').strip()
        if not reason:
            return Response({'detail': 'Please give a reason.'}, status=400)
        try:
            day = datetime.strptime(str(request.data.get('date') or ''), '%Y-%m-%d').date()
        except ValueError:
            return Response({'detail': 'Choose a valid date.'}, status=400)
        emp = hide_admin_attendance(request.user, Employee.objects.filter(pk=request.data.get('employee')), path='').first()
        if emp is None:
            return Response({'detail': 'Employee not found.'}, status=404)
        if emp.user_id and emp.user_id == request.user.id and not request.user.is_superuser:
            return Response({'detail': 'You cannot mark your own attendance.'}, status=403)
        try:
            req = mark_by_hand(emp, day, request.user, reason)
        except ValueError as e:
            return Response({'detail': str(e)}, status=400)
        return Response({'id': req.id, 'date': day.isoformat(), 'half_day': req.half_day}, status=201)

    @action(detail=True, methods=['post'], url_path='correction', permission_classes=[IsDirectorOrAdmin])
    def correction(self, request, pk=None):
        record = self.get_object()
        # Owner, 9 Dec 2026: the Admin is the main role; the Director's own attendance is corrected by the Admin.
        if not request.user.is_superuser and request.user.role == 'director' and record.employee.user_id == request.user.id:
            return Response({'detail': 'Your own attendance is corrected by the Admin. Please ask the Admin.'}, status=403)
        new_status = request.data.get('status')
        notes = (request.data.get('correction_notes') or '').strip()

        valid_statuses = {code for code, _ in AttendanceRecord.STATUS_CHOICES}
        if new_status and new_status not in valid_statuses:
            return Response({'detail': 'Invalid attendance status.'}, status=400)
        if not notes:
            return Response({'detail': 'A reason is required for every correction.'}, status=400)

        if new_status in ('PRESENT', 'WFH', 'HALF_DAY'):
            # Owner, 5 Dec 2026: the person did work that day, so the automatic no-check-in LOP goes.
            from apps.leave.models import LeaveRequest
            from apps.leave.views import revoke_leave_days
            iso = record.date.isoformat()
            for auto in LeaveRequest.objects.filter(employee=record.employee, status='APPROVED', auto_marked=True,
                                                    start_date__lte=record.date, end_date__gte=record.date):
                if iso in (auto.lop_dates or []) and iso not in (auto.revoked_dates or []):
                    revoke_leave_days(auto, [iso], request.user, f'Attendance corrected: {notes}')
            # (revoke removes a today/future record; keep one for this correction)
            record = (AttendanceRecord.objects.filter(pk=record.pk).first()
                      or AttendanceRecord.objects.create(employee=record.employee, date=record.date, status='ABSENT'))

        old_status = record.status
        out_txt = ''
        out_raw = (request.data.get('check_out_time') or '').strip()
        if out_raw:
            # Forgot to check out (logic-gap fix 2 Dec 2026): the Director/Admin enters the real time.
            try:
                out_t = datetime.strptime(out_raw[:5], '%H:%M').time()
            except ValueError:
                return Response({'detail': 'Check-out time must look like 17:00.'}, status=400)
            if not record.check_in_time or out_t <= record.check_in_time:
                return Response({'detail': 'Check-out time must be after the check-in time.'}, status=400)
            record.check_out_time = out_t
            is_half = apply_check_out(record, out_t)
            if not new_status and record.status in ('PRESENT', 'HALF_DAY'):
                record.status = 'HALF_DAY' if is_half else 'PRESENT'
            out_txt = f' Check-out set to {ampm(out_t)}.'
        if new_status:
            record.status = new_status
        stamp = f"{timezone.localtime():%d %b %Y} {ampm(timezone.localtime())}"
        who = request.user.get_full_name() or request.user.email
        entry = f'[{stamp}] {who}: {old_status} -> {record.status}.{out_txt} Reason: {notes}'
        record.correction_notes = f'{record.correction_notes}\n{entry}'.strip()
        record.missed_check_out = False
        record.corrected_by = request.user
        record.save()

        return Response(AttendanceRecordSerializer(record).data)


class OfficeLocationViewSet(viewsets.ModelViewSet):
    """Office locations for trusted check-in. Only the Admin sets them; the Director views (owner, 30 Nov 2026)."""
    serializer_class = OfficeLocationSerializer
    queryset = OfficeLocation.objects.all()
    permission_classes = [IsDirectorOrAdmin]

    def get_queryset(self):
        # Owner, 9 Dec 2026: the office location is the Admin's setting; the Director doesn't see it.
        u = self.request.user
        return OfficeLocation.objects.all() if (u.is_superuser or u.role == 'admin') else OfficeLocation.objects.none()

    def _director_only(self):
        u = self.request.user
        if not (u.is_superuser or u.role == 'admin'):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied('Only the Admin can change office locations.')

    def perform_create(self, serializer):
        self._director_only()
        serializer.save(updated_by=self.request.user)

    def perform_update(self, serializer):
        self._director_only()
        serializer.save(updated_by=self.request.user)

    def perform_destroy(self, instance):
        self._director_only()
        instance.delete()


class HolidayViewSet(viewsets.ModelViewSet):
    """Holidays and company leave days. Everyone sees them; the Director/Admin add and remove.
    ?year=YYYY filters by year. Adding accepts a range: {date, end_date, name, kind} creates one
    holiday per day (Sundays skipped), e.g. a Christmas break 24-28 Dec (owner, 2 Dec 2026)."""
    serializer_class = HolidaySerializer
    pagination_class = None
    http_method_names = ['get', 'post', 'delete', 'head', 'options']

    def get_permissions(self):
        if self.request.method in permissions.SAFE_METHODS:
            return [permissions.IsAuthenticated()]
        return [IsDirectorOrAdmin()]

    def get_queryset(self):
        qs = Holiday.objects.all()
        year = self.request.query_params.get('year')
        return qs.filter(date__year=year) if year else qs

    def create(self, request, *args, **kwargs):
        from datetime import date as date_cls, timedelta
        from django.db import transaction
        from rest_framework.exceptions import ValidationError
        from apps.training.models import ClassSchedule
        from .holidays import holiday_added, alerts_together
        ser = HolidaySerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        start = ser.validated_data['date']
        raw_end = (request.data.get('end_date') or '').strip() if isinstance(request.data.get('end_date'), str) else request.data.get('end_date')
        try:
            end = date_cls.fromisoformat(str(raw_end)) if raw_end else start
        except ValueError:
            raise ValidationError({'detail': 'The "to" date is not valid.'})
        if end < start:
            raise ValidationError({'detail': 'The "to" date cannot be before the "from" date.'})
        if (end - start).days > 31:
            raise ValidationError({'detail': 'A holiday period can be at most a month long.'})
        days, d = [], start
        while d <= end:
            if d.weekday() != 6 and not Holiday.objects.filter(date=d).exists():
                days.append(d)
            d += timedelta(days=1)
        if not days:
            raise ValidationError({'detail': 'These days are already holidays (or Sundays).'})
        with transaction.atomic(), alerts_together():   # 23 Dec 2026: one alert per person for a break
            for day in days:
                Holiday.objects.create(date=day, name=ser.validated_data['name'], kind=ser.validated_data.get('kind', 'PUBLIC'),
                                       created_by=request.user)
                holiday_added(day, request.user)
        classes = ClassSchedule.objects.filter(scheduled_date__in=days, status__in=['SCHEDULED', 'IN_PROGRESS', 'RESCHEDULED']).count()
        return Response({'added': len(days), 'from': start, 'to': end, 'classes_that_day': classes}, status=201)

    @action(detail=False, methods=['get', 'post'], url_path='public')
    def public(self, request):
        """GET ?year=: the Kerala public holidays known for that year (and which are added).
        POST {year}: add the missing ones (Director/Admin)."""
        from .public_holidays import KERALA_PUBLIC_HOLIDAYS, load_public_holidays
        year = int(request.data.get('year') or request.query_params.get('year') or timezone.localdate().year)
        if request.method == 'POST':
            if not is_director_or_admin(request.user):
                return Response({'detail': 'Only the Director or Admin can add holidays.'}, status=403)
            added = load_public_holidays(year, request.user)
            return Response({'added': len(added), 'year': year})
        have = set(Holiday.objects.filter(date__year=year).values_list('date', flat=True))
        today = timezone.localdate()
        rows = [{'date': d, 'name': n, 'added': d in have, 'sunday': d.weekday() == 6, 'past': d < today}
                for d, n in KERALA_PUBLIC_HOLIDAYS.get(year, [])]
        return Response({'year': year, 'known': bool(rows), 'holidays': rows,
                         'missing': sum(1 for r in rows if not r['added'] and not r['sunday'] and not r['past'])})

    def perform_destroy(self, instance):
        from django.db import transaction
        from .holidays import holiday_removed
        day = instance.date
        with transaction.atomic():
            instance.delete()
            holiday_removed(day, self.request.user)

    @action(detail=False, methods=['post'], url_path='remove')
    def remove_many(self, request):
        """POST {ids: [...]}: remove several holiday days together (a whole break), so each person whose
        leave changes gets one alert, not one per day (23 Dec 2026 gap fix). Director/Admin."""
        from django.db import transaction
        from .holidays import holiday_removed, alerts_together
        ids = request.data.get('ids') or []
        if not isinstance(ids, list) or not ids:
            return Response({'detail': 'Choose the holiday days to remove.'}, status=400)
        rows = list(Holiday.objects.filter(pk__in=ids).order_by('date'))
        if not rows:
            return Response({'detail': 'These holidays were already removed.'}, status=404)
        with transaction.atomic(), alerts_together():
            for h in rows:
                day = h.date
                h.delete()
                holiday_removed(day, request.user)
        return Response({'removed': len(rows)})


class LopStartView(viewsets.ViewSet):
    """Go-live date for the automatic 'no check-in = Loss of Pay' rule (owner, 8 Dec 2026).
    GET: everyone (shown on the Attendance page). POST {date: 'YYYY-MM-DD' | ''}: Director/Admin."""
    permission_classes = [permissions.IsAuthenticated]

    def list(self, request):
        from .no_checkin import rule_start, SETTING_KEY
        start = rule_start()
        row = AppSetting.objects.filter(key=SETTING_KEY).select_related('updated_by').first()
        who = (row.updated_by.get_full_name() or row.updated_by.email) if row and row.updated_by else ''
        return Response({'date': start.isoformat() if start else None, 'updated_by': who,
                         'updated_at': row.updated_at if row else None})

    def create(self, request):
        from .no_checkin import SETTING_KEY
        if not is_director_or_admin(request.user):
            # Owner, 16 Dec 2026: the Director and the Admin both manage the no-check-in rule (was Admin only).
            return Response({'detail': 'Only the Director or Admin can change this.'}, status=403)
        raw = (request.data.get('date') or '').strip()
        if raw:
            try:
                day = datetime.strptime(raw, '%Y-%m-%d').date()
            except ValueError:
                return Response({'detail': 'Choose a valid date.'}, status=400)
            if day < timezone.localdate():
                return Response({'detail': 'Choose today or a later date. Past days are not marked.'}, status=400)
        AppSetting.objects.update_or_create(key=SETTING_KEY, defaults={'value': raw, 'updated_by': request.user})
        from apps.audit.recorder import log_event
        log_event('Automatic Loss of Pay start date set', 'Attendance', details=raw or 'Paused', request=request)
        return self.list(request)


def month_calendar(employee, year, month):
    """One person's month, day by day (owner, 8 Dec 2026: calendar to see each employee's attendance).
    The Loss of Pay days are exactly the ones payroll cuts (payroll.calc.lop_for)."""
    import calendar as _cal
    from datetime import date as _date
    from apps.leave.models import LeaveRequest, WFHRequest
    from apps.payroll import calc
    from .holidays import holiday_map

    first = _date(year, month, 1)
    last = _date(year, month, _cal.monthrange(year, month)[1])
    today = timezone.localdate()
    holidays = holiday_map(first, last)
    records = {r.date: r for r in AttendanceRecord.objects.filter(employee=employee, date__range=[first, last])}
    _, lop_list = calc.lop_for(employee, first)
    lop = {}
    for item in lop_list:
        iso, _, note = item.partition(' ')
        lop[iso] = note.strip('()') or 'leave'
    leaves = {}
    for lv in LeaveRequest.objects.select_related('leave_type').filter(
            employee=employee, status__in=['APPROVED', 'PENDING'], start_date__lte=last, end_date__gte=first):
        d = max(lv.start_date, first)
        while d <= min(lv.end_date, last):
            iso = d.isoformat()
            if iso not in (lv.revoked_dates or []):
                kind = ('no_checkin' if lv.auto_marked else 'lop' if iso in (lv.lop_dates or [])
                        else 'comp' if iso in (lv.comp_dates or []) or lv.leave_type.code == 'COMP' else 'cl')
                leaves.setdefault(iso, []).append({'id': lv.id, 'status': lv.status, 'kind': kind,
                                                   'half_day': lv.half_day, 'type': lv.leave_type.name})
            d += timedelta(days=1)

    # Work from home asked for / approved (logic-gap fix 9 Dec 2026: shown on days still ahead).
    wfh = {}
    for w in WFHRequest.objects.filter(employee=employee, status__in=['APPROVED', 'PENDING'],
                                       start_date__lte=last, end_date__gte=first):
        d = max(w.start_date, first)
        while d <= min(w.end_date, last):
            wfh.setdefault(d.isoformat(), w.status)
            d += timedelta(days=1)

    joined = employee.date_of_joining
    left_on = getattr(employee, 'last_working_day', None)
    days, totals = [], {'present': 0, 'late': 0, 'left_early': 0, 'wfh': 0, 'half_day': 0, 'leave': 0.0,
                        'lop': 0.0, 'holiday': 0, 'not_marked': 0}
    d = first
    while d <= last:
        iso = d.isoformat()
        rec = records.get(d)
        item = {'date': iso, 'weekday': d.weekday(), 'holiday': holidays.get(d, ''), 'lop': lop.get(iso, ''),
                'leaves': leaves.get(iso, []), 'record': None, 'wfh': wfh.get(iso, ''),
                'half_leave': '', 'missed_check_out': bool(rec and rec.missed_check_out)}
        if rec:
            item['record'] = {
                'id': rec.id, 'status': rec.status, 'check_in': rec.check_in_time.strftime('%H:%M') if rec.check_in_time else '',
                'check_out': rec.check_out_time.strftime('%H:%M') if rec.check_out_time else '',
                'hours': str(rec.total_hours), 'is_late': rec.is_late, 'late_minutes': rec.late_minutes,
                'left_early': rec.left_early, 'early_minutes': rec.early_minutes, 'missed_check_out': rec.missed_check_out,
                'verified': rec.check_in_verified, 'notes': rec.correction_notes}
        approved = [l for l in item['leaves'] if l['status'] == 'APPROVED']
        if iso in lop and any(l['kind'] == 'no_checkin' for l in approved):
            item['lop'] = lop[iso] = 'no check-in'
        half = [l for l in approved if l['half_day']]
        if half:
            item['half_leave'] = half[0]['half_day']
        # Logic-gap fixes 9 Dec 2026: a day counts as worked when they checked in OR the Director/Admin
        # corrected it to Present / WFH / Half day (no check-in time then); Sunday work is shown.
        worked = bool(rec and (rec.check_in_time or rec.status in ('PRESENT', 'WFH', 'HALF_DAY')))
        if worked:
            worked_kind = ('wfh' if rec.status == 'WFH'
                           else 'half_day' if rec.status == 'HALF_DAY' or lop.get(iso) == 'half day worked'
                           else 'late' if rec.is_late else 'present')
        # One word for the colour of the day.
        if joined and d < joined:
            kind = 'not_joined'
        elif left_on and d > left_on:
            kind = 'left'
        elif worked:
            kind = worked_kind      # incl. Sundays/holidays worked; a half-day LOP stays in the LOP list
        elif d.weekday() == 6:
            kind = 'sunday'
        elif item['holiday']:
            kind = 'holiday'
        elif iso in lop:
            kind = 'no_checkin' if any(l['kind'] == 'no_checkin' for l in approved) else 'lop'
        elif approved or (rec and rec.status == 'LEAVE'):
            kind = 'leave'
        elif item['leaves']:
            kind = 'pending'
        elif rec and rec.status == 'ABSENT':
            kind = 'absent'
        elif d > today:
            kind = 'wfh_planned' if item['wfh'] else 'future'
        elif d == today:
            kind = 'today'
        else:
            kind = 'not_marked'
        item['kind'] = kind
        if kind in ('present', 'late', 'wfh', 'half_day'):
            totals['present'] += 1
        if rec and rec.is_late:
            totals['late'] += 1
        if rec and rec.left_early:
            totals['left_early'] += 1
        if kind == 'wfh':
            totals['wfh'] += 1
        if kind == 'half_day':
            totals['half_day'] += 1
        if kind == 'holiday':
            totals['holiday'] += 1
        if kind == 'not_marked':
            totals['not_marked'] += 1
        for l in approved:
            if l['kind'] in ('cl', 'comp') and iso not in lop:
                totals['leave'] += 0.5 if l['half_day'] else 1
        days.append(item)
        d += timedelta(days=1)
    lop_days, _ = calc.lop_for(employee, first)
    totals['lop'] = float(lop_days)
    return {
        'employee': {'id': employee.id, 'name': employee.full_name, 'code': employee.employee_id,
                     'work_start': (employee.work_start or OFFICE_START).strftime('%H:%M'),
                     'work_end': (employee.work_end or OFFICE_END).strftime('%H:%M')},
        'month': f'{year:04d}-{month:02d}', 'days': days, 'totals': totals,
        'lop_dates': [{'date': k, 'why': v} for k, v in sorted(lop.items())],
    }
