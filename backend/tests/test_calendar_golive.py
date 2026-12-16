"""Attendance calendar, Loss of Pay dates and the go-live date for automatic LOP (owner, 8 Dec 2026)."""
from datetime import date, datetime, timedelta
from unittest import mock

from django.core.cache import cache
from django.test import TestCase, Client
from django.utils import timezone

from apps.accounts.models import User
from apps.attendance import no_checkin
from apps.attendance.models import AttendanceRecord, Holiday
from apps.employees.models import Employee
from apps.leave.models import LeaveRequest, LeaveType

PASSWORD = 'AgenticX@2026'
MON = date(2027, 3, 8)   # a Monday


class CalendarGoLiveTest(TestCase):
    def setUp(self):
        cache.clear()
        self.client = Client()
        self.cl = LeaveType.objects.create(name='Casual Leave', code='CL')
        self.emps = {}
        for i, role in enumerate(['director', 'intern', 'trainer'], start=1):
            u = User.objects.create_user(username=role, email=f'{role}@agenticx.co.in', password=PASSWORD, role=role)
            self.emps[role] = Employee.objects.create(employee_id=f'AKSKL0200{i}', user=u, full_name=role.title(),
                                                      email=u.email, date_of_joining=date(2024, 1, 1))

    def auth(self, role):
        tok = self.client.post('/api/v1/auth/login/', {'email': f'{role}@agenticx.co.in', 'password': PASSWORD},
                               content_type='application/json').json()['token']
        return {'HTTP_AUTHORIZATION': f'Token {tok}'}

    def test_rule_paused_until_go_live_date(self):
        with mock.patch.object(no_checkin, 'START_DATE', None):
            no_checkin.mark_no_checkin(now=timezone.make_aware(datetime(2027, 3, 9, 1)), force=True)
            self.assertFalse(LeaveRequest.objects.filter(auto_marked=True).exists())
            User.objects.create_user(username='admin', email='admin@agenticx.co.in', password=PASSWORD, role='admin')
            h = self.auth('admin')
            self.assertEqual(self.client.get('/api/v1/attendance-mgmt/lop-start/', **h).json()['date'], None)
            # Owner, 16 Dec 2026: the Director may set it too (past date -> 400 means past the permission check).
            self.assertEqual(self.client.post('/api/v1/attendance-mgmt/lop-start/', {'date': '2020-01-01'},
                                              content_type='application/json', **self.auth('director')).status_code, 400)
            self.assertEqual(self.client.post('/api/v1/attendance-mgmt/lop-start/', {'date': '2020-01-01'},
                                              content_type='application/json', **h).status_code, 400)   # past
            self.assertEqual(self.client.post('/api/v1/attendance-mgmt/lop-start/', {'date': str(timezone.localdate())},
                                              content_type='application/json', **self.auth('intern')).status_code, 403)
            from apps.attendance.models import AppSetting
            AppSetting.objects.create(key='lop_start_date', value=str(MON))   # (set directly: MON is a future test date)
            no_checkin.mark_no_checkin(now=timezone.make_aware(datetime(2027, 3, 9, 1)), force=True)
            self.assertTrue(LeaveRequest.objects.filter(auto_marked=True, start_date=MON, employee=self.emps['intern']).exists())

    def test_mark_and_remove_no_checkin_by_hand(self):
        """Owner, 16 Dec 2026: Director/Admin mark a no-check-in day as LOP and can remove it again."""
        day = timezone.localdate() - timedelta(days=1)
        while day.weekday() == 6:
            day -= timedelta(days=1)
        url = '/api/v1/attendance-mgmt/records/mark-no-checkin/'
        e = self.emps['intern']
        body = lambda emp, d=day: {'employee': emp.id, 'date': str(d), 'reason': 'Absent, no information'}
        post = lambda role, b: self.client.post(url, b, content_type='application/json', **self.auth(role))
        self.assertEqual(post('trainer', body(e)).status_code, 403)                       # staff can't
        self.assertEqual(post('director', body(self.emps['director'])).status_code, 403)  # not own
        User.objects.create_user(username='admin', email='admin@agenticx.co.in', password=PASSWORD, role='admin')
        self.assertEqual(post('admin', body(self.emps['director'])).status_code, 400)     # Director: staff rules don't apply
        self.assertEqual(post('director', body(e, timezone.localdate() + timedelta(days=2))).status_code, 400)  # future
        r = post('director', body(e))
        self.assertEqual(r.status_code, 201, r.content)
        lv = LeaveRequest.objects.get(pk=r.json()['id'])
        self.assertTrue(lv.auto_marked)
        self.assertEqual(lv.lop_dates, [day.isoformat()])
        self.assertEqual(AttendanceRecord.objects.get(employee=e, date=day).status, 'ABSENT')
        self.assertEqual(post('director', body(e)).status_code, 400)                      # already marked
        # Checked in that day -> refused
        AttendanceRecord.objects.create(employee=self.emps['trainer'], date=day, check_in_time='09:30', status='PRESENT')
        self.assertEqual(post('director', body(self.emps['trainer'])).status_code, 400)
        # Holiday -> refused
        Holiday.objects.create(date=day - timedelta(days=7), name='Test')
        if (day - timedelta(days=7)).weekday() != 6:
            self.assertEqual(post('director', body(e, day - timedelta(days=7))).status_code, 400)
        # Remove LOP (the same "revoke" the Attendance page uses)
        r = self.client.post(f'/api/v1/leave-mgmt/requests/{lv.id}/revoke/', {'dates': [day.isoformat()], 'reason': 'Was at work'},
                             content_type='application/json', **self.auth('director'))
        self.assertEqual(r.status_code, 200, r.content)

    def test_calendar_days_and_lop_dates(self):
        e = self.emps['intern']
        AttendanceRecord.objects.create(employee=e, date=MON, check_in_time='09:45', check_out_time='17:00',
                                        status='PRESENT', is_late=True, late_minutes=15, total_hours=7.25)
        AttendanceRecord.objects.create(employee=e, date=MON + timedelta(days=1), status='ABSENT')
        Holiday.objects.create(date=MON + timedelta(days=2), name='Test holiday')
        LeaveRequest.objects.create(employee=e, leave_type=self.cl, start_date=MON + timedelta(days=3),
                                    end_date=MON + timedelta(days=3), reason='x', status='APPROVED', total_days=1)
        LeaveRequest.objects.create(employee=e, leave_type=self.cl, start_date=MON + timedelta(days=4),
                                    end_date=MON + timedelta(days=4), reason='x', status='APPROVED', total_days=1,
                                    lop_dates=[str(MON + timedelta(days=4))])
        r = self.client.get('/api/v1/attendance-mgmt/records/calendar/?month=2027-03', **self.auth('intern'))
        self.assertEqual(r.status_code, 200, r.content)
        days = {d['date']: d for d in r.json()['days']}
        self.assertEqual(days[str(MON)]['kind'], 'late')
        self.assertEqual(days[str(MON + timedelta(days=1))]['kind'], 'lop')          # absent = LOP in payroll
        self.assertEqual(days[str(MON + timedelta(days=2))]['kind'], 'holiday')
        self.assertEqual(days[str(MON + timedelta(days=3))]['kind'], 'leave')
        self.assertEqual(days[str(MON + timedelta(days=4))]['kind'], 'lop')
        self.assertEqual(days[str(MON - timedelta(days=1))]['kind'], 'sunday')
        self.assertEqual([x['date'] for x in r.json()['lop_dates']], [str(MON + timedelta(days=1)), str(MON + timedelta(days=4))])
        self.assertEqual(r.json()['totals']['lop'], 2.0)

    def test_staff_see_only_their_own_calendar(self):
        other = self.emps['trainer']
        r = self.client.get(f'/api/v1/attendance-mgmt/records/calendar/?month=2027-03&employee={other.id}', **self.auth('intern'))
        self.assertEqual(r.json()['employee']['id'], self.emps['intern'].id)
        r = self.client.get(f'/api/v1/attendance-mgmt/records/calendar/?month=2027-03&employee={other.id}', **self.auth('director'))
        self.assertEqual(r.json()['employee']['id'], other.id)

    def test_calendar_gap_fixes(self):
        """9 Dec 2026: corrected days, Sunday work, after leaving, half day worked, planned WFH, own calendar."""
        from apps.leave.models import WFHRequest
        e = self.emps['intern']
        # Corrected to Present by the Admin, no check-in time -> Present (not "No record")
        AttendanceRecord.objects.create(employee=e, date=MON, status='PRESENT', correction_notes='forgot')
        # Worked on Sunday -> shown as worked
        AttendanceRecord.objects.create(employee=e, date=MON - timedelta(days=1), check_in_time='10:00', status='PRESENT')
        # Half day worked (LOP for the other half) -> Half day, still in the LOP list
        AttendanceRecord.objects.create(employee=e, date=MON + timedelta(days=1), check_in_time='09:30',
                                        check_out_time='12:00', status='HALF_DAY', total_hours=2.5)
        # Planned work from home
        WFHRequest.objects.create(employee=e, start_date=MON + timedelta(days=5), end_date=MON + timedelta(days=5),
                                  reason='x', status='APPROVED')
        r = self.client.get('/api/v1/attendance-mgmt/records/calendar/?month=2027-03', **self.auth('intern')).json()
        days = {d['date']: d for d in r['days']}
        self.assertEqual(days[str(MON)]['kind'], 'present')
        self.assertEqual(days[str(MON - timedelta(days=1))]['kind'], 'present')
        self.assertEqual(days[str(MON + timedelta(days=1))]['kind'], 'half_day')
        self.assertIn(str(MON + timedelta(days=1)), [x['date'] for x in r['lop_dates']])
        self.assertEqual(days[str(MON + timedelta(days=5))]['kind'], 'wfh_planned')
        self.assertEqual(r['totals']['present'], 3)
        # After the last working day -> "left"
        e.last_working_day = MON + timedelta(days=2)
        e.save(update_fields=['last_working_day'])
        r = self.client.get(f'/api/v1/attendance-mgmt/records/calendar/?month=2027-03&employee={e.id}',
                            **self.auth('director')).json()
        self.assertEqual({d['date']: d for d in r['days']}[str(MON + timedelta(days=3))]['kind'], 'left')
        # The Director can open their own month
        me = self.emps['director']
        r = self.client.get(f'/api/v1/attendance-mgmt/records/calendar/?month=2027-03&employee={me.id}', **self.auth('director'))
        self.assertEqual(r.json()['employee']['id'], me.id)

    def test_director_never_sees_admin_attendance(self):
        """Owner, 9 Dec 2026: the Admin sees everyone; the Director doesn't see the Admin's attendance."""
        u = User.objects.create_user(username='admin', email='admin@agenticx.co.in', password=PASSWORD, role='admin')
        adm = Employee.objects.create(employee_id='AKSKL02009', user=u, full_name='Admin', email=u.email,
                                      date_of_joining=date(2024, 1, 1))
        AttendanceRecord.objects.create(employee=adm, date=MON, check_in_time='09:30', status='PRESENT')
        AttendanceRecord.objects.create(employee=self.emps['director'], date=MON, check_in_time='09:30', status='PRESENT')
        d, a = self.auth('director'), self.auth('admin')
        # register
        names = [x['employee_name'] if 'employee_name' in x else x.get('employee') for x in
                 self.client.get(f'/api/v1/attendance-mgmt/records/?date={MON}', **d).json()['results']]
        self.assertEqual(len(names), 1)
        self.assertEqual(len(self.client.get(f'/api/v1/attendance-mgmt/records/?date={MON}', **a).json()['results']), 2)
        # calendar: Director asking for the Admin gets nothing; the Admin can open the Director's month
        self.assertEqual(self.client.get(f'/api/v1/attendance-mgmt/records/calendar/?month=2027-03&employee={adm.id}', **d).status_code, 404)
        r = self.client.get(f'/api/v1/attendance-mgmt/records/calendar/?month=2027-03&employee={self.emps["director"].id}', **a)
        self.assertEqual(r.json()['employee']['id'], self.emps['director'].id)
        # CSV
        self.assertNotIn('AKSKL02009', self.client.get('/api/v1/analytics/export/attendance/', **d).content.decode())

    def test_admin_is_main_audit_correction_balance(self):
        """Owner, 9 Dec 2026: the audit log is Admin only, and the Director can't correct
        their own attendance or change their own leave balance (the Admin does)."""
        from apps.audit.models import AuditLog
        from apps.leave.models import LeaveBalance
        u = User.objects.create_user(username='admin', email='admin@agenticx.co.in', password=PASSWORD, role='admin')
        adm = Employee.objects.create(employee_id='AKSKL02009', user=u, full_name='Admin', email=u.email,
                                      date_of_joining=date(2024, 1, 1))
        adm_rec = AttendanceRecord.objects.create(employee=adm, date=MON, check_in_time='09:30', status='PRESENT')
        AuditLog.objects.create(actor=u, action='Logged in', module='Accounts')
        d, a = self.auth('director'), self.auth('admin')
        # The audit log is Admin only (owner, 9 Dec 2026)
        self.assertEqual(self.client.get('/api/v1/audit-mgmt/logs/', **d).status_code, 403)
        rows = self.client.get('/api/v1/audit-mgmt/logs/?page_size=200', **a).json()['results']
        self.assertTrue([x for x in rows if x['actor'] == u.id])
        # Director's own attendance: corrected by the Admin only
        rec = AttendanceRecord.objects.create(employee=self.emps['director'], date=MON, check_in_time='09:30', status='PRESENT')
        url = f'/api/v1/attendance-mgmt/records/{rec.id}/correction/'
        body = {'status': 'WFH', 'correction_notes': 'x'}
        self.assertEqual(self.client.post(url, body, content_type='application/json', **d).status_code, 403)
        self.assertEqual(self.client.post(url, body, content_type='application/json', **a).status_code, 200)
        # Director's own leave balance: changed by the Admin only
        lt = LeaveType.objects.first() or LeaveType.objects.create(name='Casual Leave', code='CL', max_days_per_year=12)
        bal = LeaveBalance.objects.create(employee=self.emps['director'], leave_type=lt, year=2027, allocated_days=12)
        burl = f'/api/v1/leave-mgmt/balances/{bal.id}/'
        self.assertEqual(self.client.patch(burl, {'allocated_days': 20}, content_type='application/json', **d).status_code, 403)
        self.assertEqual(self.client.patch(burl, {'allocated_days': 20}, content_type='application/json', **a).status_code, 200)
