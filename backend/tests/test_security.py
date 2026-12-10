"""Security fixes (owner "fix all", 5 Dec 2026)."""
import io
from datetime import date

from django.core.cache import cache
from django.db import connection
from django.test import TestCase, Client

from apps.accounts.models import User
from apps.accounts.security import safe_csv_writer
from apps.employees.models import Employee
from apps.notifications.models import Notification
from apps.payroll.models import PayProfile

PASSWORD = 'AgenticX@2026'


class SecurityTest(TestCase):
    def setUp(self):
        cache.clear()
        self.client = Client()
        self.director = User.objects.create_user(username='d', email='d@agenticx.co.in', password=PASSWORD, role='director')
        self.staff = User.objects.create_user(username='s', email='s@agenticx.co.in', password=PASSWORD, role='intern')

    def login(self, email, pw):
        return self.client.post('/api/v1/auth/login/', {'email': email, 'password': pw}, content_type='application/json')

    def test_login_locks_after_five_wrong_passwords(self):
        for _ in range(5):
            self.assertEqual(self.login('s@agenticx.co.in', 'nope').status_code, 401)
        r = self.login('s@agenticx.co.in', PASSWORD)          # even the right password waits now
        self.assertEqual(r.status_code, 429)
        self.assertTrue(Notification.objects.filter(recipient=self.director, category='SECURITY').exists())
        self.assertEqual(self.login('d@agenticx.co.in', PASSWORD).status_code, 200)   # others unaffected
        cache.clear()
        self.assertEqual(self.login('s@agenticx.co.in', PASSWORD).status_code, 200)

    def test_same_message_for_unknown_email_and_unset_password(self):
        User.objects.create_user(username='n', email='n@agenticx.co.in', password=None, role='intern')
        a = self.login('nobody@agenticx.co.in', 'x').json()['detail']
        b = self.login('n@agenticx.co.in', 'x').json()['detail']
        c = self.login('s@agenticx.co.in', 'x').json()['detail']
        self.assertEqual(a, b)
        self.assertEqual(b, c)

    def test_csv_formulas_are_made_plain_text(self):
        f = io.StringIO()
        safe_csv_writer(f).writerow(['=HYPERLINK("x")', '+1+2', '-500', '@SUM(A1)', 'normal', 12])
        self.assertEqual(f.getvalue().strip(), '"\'=HYPERLINK(""x"")",\'+1+2,-500,\'@SUM(A1),normal,12')

    def test_pay_ids_are_encrypted_in_the_database(self):
        emp = Employee.objects.create(employee_id='AKSKL02009', user=self.staff, full_name='S', email=self.staff.email,
                                      date_of_joining=date(2024, 1, 1))
        PayProfile.objects.create(employee=emp, pan='ABCDE1234F', bank_account='123456789012', uan='', esi_number='')
        c = connection.cursor()
        c.execute('select pan, bank_account, uan from payroll_payprofile where employee_id=%s', [emp.id])
        pan, acct, uan = c.fetchone()
        self.assertTrue(pan.startswith('enc:') and 'ABCDE' not in pan)
        self.assertTrue(acct.startswith('enc:') and '1234567' not in acct)
        self.assertEqual(uan, '')
        p = PayProfile.objects.get(employee=emp)
        self.assertEqual((p.pan, p.bank_account), ('ABCDE1234F', '123456789012'))

    def test_django_admin_page_is_off(self):
        self.assertNotEqual(self.client.get('/admin/login/').status_code, 200)

    def test_forwarded_for_header_not_trusted_by_default(self):
        from apps.accounts.security import client_ip
        from django.test import RequestFactory
        req = RequestFactory().get('/', HTTP_X_FORWARDED_FOR='1.2.3.4', REMOTE_ADDR='10.0.0.5')
        self.assertEqual(client_ip(req), '10.0.0.5')
