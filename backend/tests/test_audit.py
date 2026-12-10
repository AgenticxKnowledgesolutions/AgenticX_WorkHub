"""Audit log (requirement 4.13, built 26 Nov 2026)."""
from datetime import date

from django.test import TestCase, Client

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.employees.models import Employee
from apps.leave.models import LeaveType, LeaveBalance

PASSWORD = 'AgenticX@2026'


class AuditTest(TestCase):
    def setUp(self):
        self.client = Client()
        self.emps = {}
        for i, role in enumerate(['director', 'admin', 'trainer'], start=1):
            u = User.objects.create_user(username=role, email=f'{role}@agenticx.co.in', password=PASSWORD, role=role)
            self.emps[role] = Employee.objects.create(employee_id=f'AKSKL0200{i}', user=u, full_name=role.title(),
                                                      email=u.email, date_of_joining=date(2024, 1, 1))
        self.cl = LeaveType.objects.create(name='Casual Leave', code='CL')
        LeaveBalance.objects.create(employee=self.emps['trainer'], leave_type=self.cl, year=2027, allocated_days=5)
        AuditLog.objects.all().delete()

    def login(self, role, password=PASSWORD):
        return self.client.post('/api/v1/auth/login/', {'email': f'{role}@agenticx.co.in', 'password': password},
                                content_type='application/json')

    def h(self, role):
        return {'HTTP_AUTHORIZATION': f"Token {self.login(role).json()['token']}"}

    def test_logins_and_failed_logins_recorded_without_password(self):
        self.login('trainer', 'wrong-pass')
        self.login('trainer')
        actions = list(AuditLog.objects.values_list('action', flat=True))
        self.assertIn('Login failed', actions)
        self.assertIn('Logged in', actions)
        for e in AuditLog.objects.all():
            self.assertNotIn('wrong-pass', str(e.details) + str(e.changes))
            self.assertNotIn(PASSWORD, str(e.details) + str(e.changes))

    def test_change_records_who_and_before_after(self):
        h = self.h('trainer')
        r = self.client.post('/api/v1/leave-mgmt/requests/', {'leave_type': self.cl.id, 'start_date': '2027-03-08',
                             'end_date': '2027-03-08', 'reason': 'Family'}, content_type='application/json', **h)
        rid = r.json()['id']
        self.client.post(f'/api/v1/leave-mgmt/requests/{rid}/approve/', {}, content_type='application/json', **self.h('director'))
        upd = AuditLog.objects.filter(module='Leave', action='Leave Request updated', target_id=str(rid)).first()
        self.assertIsNotNone(upd)
        self.assertEqual(upd.actor.email, 'director@agenticx.co.in')
        self.assertEqual(upd.changes['status'], ['PENDING', 'APPROVED'])
        self.assertIsNotNone(upd.ip_address)
        created = AuditLog.objects.get(module='Leave', action='Leave Request created', target_id=str(rid))
        self.assertEqual(created.actor.email, 'trainer@agenticx.co.in')

    def test_only_director_admin_can_read_and_nobody_can_edit(self):
        self.login('trainer')
        self.assertEqual(self.client.get('/api/v1/audit-mgmt/logs/', **self.h('trainer')).status_code, 403)
        r = self.client.get('/api/v1/audit-mgmt/logs/?module=Accounts', **self.h('admin'))
        self.assertEqual(r.status_code, 200)
        self.assertTrue(all(row['module'] == 'Accounts' for row in r.json()['results']))
        # Owner, 9 Dec 2026: Admin only; the Director gets nothing.
        self.assertEqual(self.client.get('/api/v1/audit-mgmt/logs/', **self.h('director')).status_code, 403)
        self.assertEqual(self.client.get('/api/v1/audit-mgmt/logs/filters/', **self.h('director')).status_code, 403)
        entry = AuditLog.objects.first()
        self.assertEqual(self.client.delete(f'/api/v1/audit-mgmt/logs/{entry.id}/', **self.h('admin')).status_code, 405)
        self.assertEqual(self.client.patch(f'/api/v1/audit-mgmt/logs/{entry.id}/', {'action': 'x'},
                                           content_type='application/json', **self.h('admin')).status_code, 405)
        f = self.client.get('/api/v1/audit-mgmt/logs/filters/', **self.h('admin')).json()
        self.assertIn('Accounts', f['modules'])

    def test_password_change_logged_but_never_the_password(self):
        h = self.h('trainer')
        self.client.post('/api/v1/auth/change-password/', {'current_password': PASSWORD, 'new_password': 'New#Pass2026'},
                         content_type='application/json', **h)
        e = AuditLog.objects.get(action='Password changed')
        self.assertNotIn('New#Pass2026', str(e.changes) + e.details)
        self.assertFalse(AuditLog.objects.filter(changes__has_key='password').exists())
