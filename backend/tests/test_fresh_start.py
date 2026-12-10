"""Fresh start on an empty server (owner, 9 Dec 2026)."""
from io import StringIO

from django.core import mail
from django.core.management import call_command
from django.test import TestCase, Client, override_settings

from apps.accounts.models import User
from apps.employees.models import Employee
from apps.leave.models import LeaveType, LeaveBalance
from apps.training.models import Course


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend', SITE_URL='http://testserver')
class FreshStartTest(TestCase):
    def test_empty_server_gets_admin_leave_types_courses(self):
        out = StringIO()
        call_command('setup_fresh_start', '--admin-name', 'Real Admin', '--admin-email', 'Boss@Example.com', stdout=out)
        self.assertIn('/set-password?uid=', out.getvalue())
        u = User.objects.get(email='boss@example.com')
        self.assertEqual(u.role, 'admin')
        self.assertFalse(u.has_usable_password())
        emp = Employee.objects.get(user=u)
        self.assertEqual(emp.employee_id, 'AKSKL02001')
        self.assertTrue(LeaveType.objects.filter(code='CL', is_active=True).exists())
        self.assertTrue(LeaveType.objects.filter(code='COMP', is_active=True).exists())
        self.assertTrue(LeaveBalance.objects.filter(employee=emp).exists())
        self.assertGreaterEqual(Course.objects.count(), 9)
        self.assertEqual(mail.outbox[-1].to, ['boss@example.com'])
        # running again makes no second Admin
        call_command('setup_fresh_start', '--admin-name', 'Other', '--admin-email', 'other@example.com', stdout=StringIO())
        self.assertEqual(User.objects.filter(role='admin').count(), 1)
        self.assertEqual(LeaveType.objects.filter(code='CL').count(), 1)
