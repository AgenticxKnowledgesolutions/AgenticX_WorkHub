"""Trusted attendance (27 Nov 2026): office check-in only inside the office area; WFH anywhere."""
from datetime import date

from django.test import TestCase, Client

from apps.accounts.models import User
from apps.attendance.models import AttendanceRecord, OfficeLocation
from apps.employees.models import Department, Designation, Employee

PASSWORD = 'AgenticX@2026'
OFFICE = (8.893200, 76.614100)          # a point in Kollam
NEAR = (8.893700, 76.614100)            # about 55 m north
FAR = (8.910000, 76.614100)             # about 1.9 km north


class TrustedAttendanceTest(TestCase):
    def setUp(self):
        self.client = Client()
        dept = Department.objects.create(name='Ops', code='DEPT-OPS')
        desig = Designation.objects.create(title='Staff', code='DES-STF', department=dept)
        for i, role in enumerate(['director', 'admin', 'trainer', 'intern'], start=1):
            user = User.objects.create_user(username=role, email=f'{role}@agenticx.co.in', password=PASSWORD, role=role)
            Employee.objects.create(employee_id=f'AKSKL0200{i}', user=user, full_name=role.title(), email=user.email,
                                    date_of_joining=date(2024, 1, 1), department=dept, designation=desig)

    def auth(self, role):
        r = self.client.post('/api/v1/auth/login/', {'email': f'{role}@agenticx.co.in', 'password': PASSWORD},
                             content_type='application/json')
        return {'HTTP_AUTHORIZATION': f"Token {r.json()['token']}"}

    def check_in(self, role, point=None, wfh=False, accuracy=20):
        data = {'is_wfh': wfh}
        if point:
            data.update(latitude=point[0], longitude=point[1], accuracy=accuracy)
        return self.client.post('/api/v1/attendance-mgmt/records/check-in/', data, content_type='application/json', **self.auth(role))

    def set_office(self):
        return OfficeLocation.objects.create(name='Kollam office', latitude=OFFICE[0], longitude=OFFICE[1], radius_m=150)

    def test_office_check_in_inside_is_verified(self):
        self.set_office()
        r = self.check_in('trainer', NEAR)
        self.assertEqual(r.status_code, 200, r.content)
        rec = AttendanceRecord.objects.get(employee__user__role='trainer')
        self.assertTrue(rec.check_in_verified)
        self.assertEqual(rec.status, 'PRESENT')
        self.assertLess(rec.check_in_distance_m, 100)

    def test_director_admin_free_of_check_in_rules(self):
        """Owner, 16 Dec 2026: office location, WFH request and late rules are for staff only."""
        self.set_office()
        r = self.check_in('director', FAR)                 # outside the office: still accepted
        self.assertEqual(r.status_code, 200, r.content)
        rec = AttendanceRecord.objects.get(employee__user__role='director')
        self.assertFalse(rec.is_late)
        self.assertFalse(rec.check_in_verified)
        self.assertEqual(self.check_in('admin', wfh=True).status_code, 200)   # WFH without a request
        self.assertEqual(self.check_in('intern', wfh=True).json()['code'], 'wfh_not_requested')   # staff still need one

    def test_office_check_in_outside_is_refused(self):
        self.set_office()
        r = self.check_in('trainer', FAR)
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()['code'], 'outside_office')
        self.assertFalse(AttendanceRecord.objects.filter(check_in_time__isnull=False).exists())

    def test_office_check_in_needs_location_and_precision(self):
        self.set_office()
        self.assertEqual(self.check_in('trainer').json()['code'], 'location_required')
        self.assertEqual(self.check_in('trainer', NEAR, accuracy=5000).json()['code'], 'location_inaccurate')

    def test_wfh_allowed_anywhere_and_location_kept(self):
        from django.utils import timezone
        from apps.leave.models import WFHRequest
        if timezone.localdate().weekday() == 6:
            return
        self.set_office()
        # Since 1 Dec 2026 WFH check-in needs a WFH request for the day.
        WFHRequest.objects.create(employee=Employee.objects.get(user__role='intern'), start_date=timezone.localdate(),
                                  end_date=timezone.localdate(), reason='x', status='APPROVED')
        r = self.check_in('intern', FAR, wfh=True)
        self.assertEqual(r.status_code, 200, r.content)
        rec = AttendanceRecord.objects.get(employee__user__role='intern')
        self.assertEqual(rec.status, 'WFH')
        self.assertFalse(rec.check_in_verified)
        self.assertGreater(rec.check_in_distance_m, 1000)

    def test_without_office_set_check_in_still_works(self):
        self.assertEqual(self.check_in('trainer').status_code, 200)
        self.assertFalse(AttendanceRecord.objects.get(employee__user__role='trainer').check_in_verified)

    def test_only_admin_sets_office(self):
        body = {'name': 'Kollam office', 'latitude': OFFICE[0], 'longitude': OFFICE[1], 'radius_m': 150}
        url = '/api/v1/attendance-mgmt/offices/'
        self.assertEqual(self.client.post(url, body, content_type='application/json', **self.auth('trainer')).status_code, 403)
        self.assertEqual(self.client.post(url, body, content_type='application/json', **self.auth('intern')).status_code, 403)
        self.assertEqual(self.client.post(url, body, content_type='application/json', **self.auth('admin')).status_code, 201)
        self.assertEqual(self.client.post(url, {**body, 'name': 'Branch'}, content_type='application/json', **self.auth('director')).status_code, 403)
        self.assertEqual(len(self.client.get(url, **self.auth('director')).json().get('results', [None]) or []), 0)   # Director: hidden (owner, 9 Dec 2026)
        self.assertEqual(self.client.get(url, **self.auth('admin')).status_code, 200)
        today = self.client.get('/api/v1/attendance-mgmt/records/today/', **self.auth('trainer')).json()
        self.assertTrue(today['office_check_required'])
