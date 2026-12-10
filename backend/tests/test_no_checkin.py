"""No check-in all day = Loss of Pay, marked once the day is over (owner, 2 + 5 Dec 2026)."""
from datetime import date, datetime, timedelta
from unittest import mock

from django.test import TestCase, Client
from django.utils import timezone

from apps.accounts.models import User
from apps.attendance import no_checkin
from apps.attendance.models import AttendanceRecord
from apps.employees.models import Department, Designation, Employee
from apps.leave.models import LeaveType, LeaveRequest

PASSWORD = 'AgenticX@2026'
MON = date(2027, 3, 8)          # a Monday
TUE = MON + timedelta(days=1)


def at(d, hh, mm=0):
    return timezone.make_aware(datetime(d.year, d.month, d.day, hh, mm))


@mock.patch.object(no_checkin, 'START_DATE', MON)
class NoCheckinTest(TestCase):
    def setUp(self):
        self.client = Client()
        dept = Department.objects.create(name='Ops', code='DEPT-OPS')
        desig = Designation.objects.create(title='Staff', code='DES-STF', department=dept)
        self.cl = LeaveType.objects.create(name='Casual Leave', code='CL')
        self.emps = {}
        for i, role in enumerate(['director', 'admin', 'trainer', 'intern'], start=1):
            user = User.objects.create_user(username=role, email=f'{role}@agenticx.co.in', password=PASSWORD, role=role)
            self.emps[role] = Employee.objects.create(employee_id=f'AKSKL0200{i}', user=user, full_name=role.title(),
                                                      email=user.email, date_of_joining=date(2024, 1, 1),
                                                      department=dept, designation=desig)

    def run_at(self, when):
        return no_checkin.mark_no_checkin(now=when, force=True)

    def test_marks_lop_only_after_the_day_is_over(self):
        self.run_at(at(MON, 23, 59))
        self.assertFalse(LeaveRequest.objects.filter(start_date=MON).exists())   # same day: not marked yet
        AttendanceRecord.objects.create(employee=self.emps['trainer'], date=MON, check_in_time='19:20', status='PRESENT')
        self.run_at(at(TUE, 0, 5))
        lv = LeaveRequest.objects.get(employee=self.emps['intern'], start_date=MON)
        self.assertTrue(lv.auto_marked)
        self.assertEqual(lv.status, 'APPROVED')
        self.assertEqual(lv.lop_dates, [str(MON)])
        self.assertEqual(AttendanceRecord.objects.get(employee=self.emps['intern'], date=MON).status, 'ABSENT')
        # Checked-in trainer and exempt Director/Admin are not marked.
        self.assertFalse(LeaveRequest.objects.filter(start_date=MON).exclude(employee=self.emps['intern']).exists())
        # Running again does not double it.
        self.run_at(at(TUE, 10, 0))
        self.assertEqual(LeaveRequest.objects.filter(employee=self.emps['intern'], start_date=MON).count(), 1)

    def test_leave_days_and_half_day(self):
        LeaveRequest.objects.create(employee=self.emps['intern'], leave_type=self.cl, start_date=MON, end_date=MON,
                                    reason='x', status='PENDING')
        LeaveRequest.objects.create(employee=self.emps['trainer'], leave_type=self.cl, start_date=MON, end_date=MON,
                                    half_day='FIRST', total_days=0.5, reason='x', status='APPROVED')
        self.run_at(at(TUE, 1))
        self.assertFalse(LeaveRequest.objects.filter(employee=self.emps['intern'], auto_marked=True).exists())
        half = LeaveRequest.objects.get(employee=self.emps['trainer'], auto_marked=True)
        self.assertEqual(half.half_day, 'SECOND')       # the other half becomes LOP
        self.assertEqual(float(half.total_days), 0.5)

    def test_sunday_and_before_joining_not_marked(self):
        sun = MON - timedelta(days=1)
        e = self.emps['intern']
        e.date_of_joining = TUE
        e.save()
        self.run_at(at(TUE, 1))
        self.assertFalse(LeaveRequest.objects.filter(start_date=sun).exists())
        self.assertFalse(LeaveRequest.objects.filter(employee=e).exists())

    def token(self, role):
        return self.client.post('/api/v1/auth/login/', {'email': f'{role}@agenticx.co.in', 'password': PASSWORD},
                                content_type='application/json').json()['token']

    def test_hidden_from_leave_requests_shown_on_attendance(self):
        self.run_at(at(TUE, 1))
        lv = LeaveRequest.objects.get(employee=self.emps['intern'], start_date=MON, auto_marked=True)
        for role in ('intern', 'director'):
            r = self.client.get('/api/v1/leave-mgmt/requests/', HTTP_AUTHORIZATION=f'Token {self.token(role)}')
            ids = [x['id'] for x in r.json()['results']] if isinstance(r.json(), dict) else [x['id'] for x in r.json()]
            self.assertNotIn(lv.id, ids)
        r = self.client.get(f'/api/v1/attendance-mgmt/records/?date={MON}', HTTP_AUTHORIZATION=f'Token {self.token("intern")}')
        rows = r.json()['results'] if isinstance(r.json(), dict) else r.json()
        self.assertEqual(rows[0]['no_checkin_lop']['id'], lv.id)

    def test_correcting_to_present_removes_lop(self):
        self.run_at(at(TUE, 1))
        rec = AttendanceRecord.objects.get(employee=self.emps['intern'], date=MON)
        r = self.client.post(f'/api/v1/attendance-mgmt/records/{rec.id}/correction/',
                             {'status': 'PRESENT', 'correction_notes': 'Was at work, phone dead'},
                             content_type='application/json', HTTP_AUTHORIZATION=f'Token {self.token("director")}')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertIsNone(r.json()['no_checkin_lop'])
        self.assertEqual(r.json()['status'], 'PRESENT')
        lv = LeaveRequest.objects.get(employee=self.emps['intern'], start_date=MON, auto_marked=True)
        self.assertEqual(lv.status, 'REVOKED')
