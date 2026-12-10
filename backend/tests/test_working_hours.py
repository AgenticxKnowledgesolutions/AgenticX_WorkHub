"""Each employee's own working hours decide late / left early / half day (owner, 5 Dec 2026)."""
from datetime import date, datetime, time
from decimal import Decimal
from unittest import mock

from django.test import TestCase, Client
from django.utils import timezone

from apps.accounts.models import User
from apps.attendance.models import AttendanceRecord
from apps.attendance.views import half_day_below
from apps.employees.models import Department, Designation, Employee

PASSWORD = 'AgenticX@2026'
DAY = date(2027, 3, 9)   # a Tuesday


def at(hh, mm=0):
    return timezone.make_aware(datetime(DAY.year, DAY.month, DAY.day, hh, mm))


class WorkingHoursTest(TestCase):
    def setUp(self):
        self.client = Client()
        dept = Department.objects.create(name='Ops', code='DEPT-OPS')
        desig = Designation.objects.create(title='Staff', code='DES-STF', department=dept)
        user = User.objects.create_user(username='t', email='t@agenticx.co.in', password=PASSWORD, role='trainer')
        self.emp = Employee.objects.create(employee_id='AKSKL02001', user=user, full_name='T', email=user.email,
                                           date_of_joining=date(2024, 1, 1), department=dept, designation=desig,
                                           work_start=time(10, 0), work_end=time(14, 0))
        tok = self.client.post('/api/v1/auth/login/', {'email': user.email, 'password': PASSWORD},
                               content_type='application/json').json()['token']
        self.auth = {'HTTP_AUTHORIZATION': f'Token {tok}'}

    def punch(self, what, when):
        with mock.patch('django.utils.timezone.localtime', return_value=when):
            return self.client.post(f'/api/v1/attendance-mgmt/records/{what}/', {}, content_type='application/json', **self.auth)

    def test_defaults_and_half_day_threshold(self):
        self.assertEqual(half_day_below(time(9, 30), time(17, 0)), Decimal('4.00'))
        self.assertEqual(half_day_below(time(9, 0), time(18, 0)), Decimal('4.00'))
        self.assertEqual(half_day_below(time(10, 0), time(14, 0)), Decimal('2.00'))

    def test_late_and_left_early_use_own_hours(self):
        r = self.punch('check-in', at(10, 5))   # no office set: office check-in allowed, not verified
        self.assertEqual(r.status_code, 200, r.content)
        rec = AttendanceRecord.objects.get(employee=self.emp, date=DAY)
        self.assertTrue(rec.is_late)
        self.assertEqual(rec.late_minutes, 5)
        self.assertEqual(rec.shift_end, time(14, 0))
        r = self.punch('check-out', at(13, 30))
        self.assertEqual(r.status_code, 200, r.content)
        rec.refresh_from_db()
        self.assertTrue(rec.left_early)
        self.assertEqual(rec.early_minutes, 30)
        self.assertNotEqual(rec.status, 'HALF_DAY')   # 3h25 is not under half of a 4-hour shift

    def test_out_time_must_be_after_in_time(self):
        director = User.objects.create_user(username='d', email='d@agenticx.co.in', password=PASSWORD, role='director')
        tok = self.client.post('/api/v1/auth/login/', {'email': director.email, 'password': PASSWORD},
                               content_type='application/json').json()['token']
        r = self.client.patch(f'/api/v1/org/employees/{self.emp.id}/', {'work_start': '14:00', 'work_end': '10:00'},
                              content_type='application/json', HTTP_AUTHORIZATION=f'Token {tok}')
        self.assertEqual(r.status_code, 400, r.content)
