"""Forgot password + emergency login link (owner, 9 Dec 2026)."""
import re
from datetime import date
from io import StringIO

from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, Client, override_settings

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.employees.models import Employee

PASSWORD = 'AgenticX@2026'


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend', SITE_URL='http://testserver')
class ForgotPasswordTest(TestCase):
    def setUp(self):
        cache.clear()
        self.client = Client()
        self.user = User.objects.create_user(username='admin', email='admin@agenticx.co.in', password=PASSWORD, role='admin')
        self.emp = Employee.objects.create(employee_id='AKSKL02001', user=self.user, full_name='Admin Person',
                                           email=self.user.email, date_of_joining=date(2024, 1, 1))

    def forgot(self, email):
        return self.client.post('/api/v1/auth/forgot-password/', {'email': email}, content_type='application/json')

    def link_from(self, text):
        m = re.search(r'set-password\?uid=([^&\s]+)&token=(\S+)', text)
        return m.group(1), m.group(2)

    def test_reset_by_email_then_old_password_stops(self):
        r = self.forgot('Admin@AgenticX.co.in')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('reset your', mail.outbox[0].subject.lower())
        uid, token = self.link_from(mail.outbox[0].body)
        r = self.client.post('/api/v1/auth/set-password/', {'uid': uid, 'token': token, 'password': 'New#Pass2026x'},
                             content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content)
        ok = self.client.post('/api/v1/auth/login/', {'email': 'admin@agenticx.co.in', 'password': 'New#Pass2026x'}, content_type='application/json')
        self.assertEqual(ok.status_code, 200)
        # link works once
        again = self.client.post('/api/v1/auth/set-password/', {'uid': uid, 'token': token, 'password': 'Other#Pass2026'},
                                 content_type='application/json')
        self.assertEqual(again.status_code, 400)
        self.assertTrue(AuditLog.objects.filter(action='Password reset requested').exists())

    def test_same_reply_for_unknown_or_blocked_and_rate_limited(self):
        known = self.forgot('admin@agenticx.co.in').json()['detail']
        self.assertEqual(self.forgot('nobody@example.com').json()['detail'], known)
        self.assertEqual(len(mail.outbox), 1)
        self.emp.employment_status = 'RESIGNED'
        self.emp.save()
        self.assertEqual(self.forgot('admin@agenticx.co.in').json()['detail'], known)
        self.assertEqual(len(mail.outbox), 1)                      # blocked: nothing sent
        self.emp.employment_status = 'ACTIVE'
        self.emp.save()
        cache.clear()
        for _ in range(5):
            self.forgot('admin@agenticx.co.in')
        self.assertEqual(len(mail.outbox), 4)                      # 3 per hour per email
        self.assertEqual(self.forgot('').status_code, 400)

    def test_emergency_command(self):
        out = StringIO()
        call_command('emergency_login_link', 'ADMIN@agenticx.co.in', stdout=out)
        self.assertIn('/set-password?uid=', out.getvalue())
        self.assertTrue(AuditLog.objects.filter(action__startswith='Emergency login link').exists())
        with self.assertRaises(CommandError):
            call_command('emergency_login_link', 'nobody@example.com', stdout=StringIO())
        self.user.is_active = self.user.is_active_employee = False
        self.user.save()
        with self.assertRaises(CommandError):
            call_command('emergency_login_link', 'admin@agenticx.co.in', stdout=StringIO())
        call_command('emergency_login_link', 'admin@agenticx.co.in', '--activate', stdout=StringIO())
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active and self.user.is_active_employee)
