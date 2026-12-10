"""Payroll (owner, 3 Dec 2026): Admin manages; one fixed monthly salary; LOP day = salary / 30;
salary advance taken fully from the next salary; everyone sees only their own pay."""
from datetime import date, timedelta
from decimal import Decimal

from django.test import TestCase, Client
from django.utils import timezone

from apps.accounts.models import User
from apps.employees.models import Department, Designation, Employee
from apps.leave.models import LeaveType, LeaveRequest
from apps.payroll.models import Salary, SalaryAdvance, Payslip

PASSWORD = 'AgenticX@2026'
TODAY = timezone.localdate()
THIS_MONTH = date(TODAY.year, TODAY.month, 1)
LAST_MONTH = (THIS_MONTH - timedelta(days=1)).replace(day=1)


class PayrollTest(TestCase):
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
        self._tok = {}

    def auth(self, role):
        if role not in self._tok:
            r = self.client.post('/api/v1/auth/login/', {'email': f'{role}@agenticx.co.in', 'password': PASSWORD},
                                 content_type='application/json')
            self._tok[role] = {'HTTP_AUTHORIZATION': f"Token {r.json()['token']}"}
        return self._tok[role]

    def post(self, url, role, data=None):
        return self.client.post(f'/api/v1/payroll/{url}', data or {}, content_type='application/json', **self.auth(role))

    def get(self, url, role):
        return self.client.get(f'/api/v1/payroll/{url}', **self.auth(role))

    def set_salary(self, role, amount, start=date(2024, 1, 1)):
        return self.post('salaries/', 'admin', {'employee': self.emps[role].id, 'monthly_salary': str(amount),
                                                'effective_from': str(start)})

    def test_only_admin_manages(self):
        self.assertEqual(self.set_salary('intern', 20000).status_code, 201)
        for role in ('director', 'trainer'):
            r = self.post('salaries/', role, {'employee': self.emps['intern'].id, 'monthly_salary': '1', 'effective_from': '2025-01-01'})
            self.assertEqual(r.status_code, 403)
            self.assertEqual(self.get(f'runs/month/?month={LAST_MONTH:%Y-%m}', role).status_code, 403)
        # The Director sees only their own salary, not the intern's.
        self.assertEqual(self.get('salaries/', 'director').json(), [])

    def test_lop_cut_is_salary_over_30(self):
        self.set_salary('intern', 30000)
        d = LAST_MONTH + timedelta(days=2)
        LeaveRequest.objects.create(employee=self.emps['intern'], leave_type=self.cl, start_date=d, end_date=d + timedelta(days=1),
                                    total_days=2, reason='x', status='APPROVED', lop_dates=[str(d), str(d + timedelta(days=1))])
        r = self.post('runs/prepare/', 'admin', {'month': f'{LAST_MONTH:%Y-%m}'})
        self.assertEqual(r.status_code, 200, r.content)
        slip = next(p for p in r.json()['payslips'] if p['employee'] == self.emps['intern'].id)
        self.assertEqual(Decimal(slip['per_day']), Decimal('1000.00'))
        self.assertEqual(Decimal(slip['lop_days']), Decimal('2'))
        self.assertEqual(Decimal(slip['lop_amount']), Decimal('2000'))
        self.assertEqual(Decimal(slip['net_pay']), Decimal('28000'))
        # Staff only see a payslip once it is finalised.
        self.assertEqual(self.get('summary/me/', 'intern').json()['payslips'], [])
        self.post('runs/finalize/', 'admin', {'month': f'{LAST_MONTH:%Y-%m}'})
        mine = self.get('summary/me/', 'intern').json()['payslips']
        self.assertEqual(len(mine), 1)
        self.assertEqual(Decimal(mine[0]['net_pay']), Decimal('28000'))
        self.assertEqual(self.get('summary/me/', 'trainer').json()['payslips'], [])

    def test_advance_taken_from_next_salary_and_remaining(self):
        self.set_salary('intern', 10000)
        r = self.post('advances/', 'intern', {'amount': '12000', 'reason': 'Medical'})
        self.assertEqual(r.status_code, 201, r.content)
        aid = r.json()['id']
        self.assertEqual(self.post('advances/', 'intern', {'amount': '500', 'reason': 'x'}).status_code, 400)  # one waiting at a time
        self.assertEqual(self.post(f'advances/{aid}/approve/', 'director').status_code, 403)
        r = self.post(f'advances/{aid}/approve/', 'admin', {'confirm_over': True})  # more than a month's salary
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['recover_from'], str(THIS_MONTH))
        # This month's salary (10,000) is not enough: 10,000 taken now, 2,000 remains for next month.
        self.post('runs/prepare/', 'admin', {'month': f'{THIS_MONTH:%Y-%m}'})
        r = self.post('runs/finalize/', 'admin', {'month': f'{THIS_MONTH:%Y-%m}'})
        slip = next(p for p in r.json()['payslips'] if p['employee'] == self.emps['intern'].id)
        self.assertEqual(Decimal(slip['advance_deduction']), Decimal('10000'))
        self.assertEqual(Decimal(slip['net_pay']), Decimal('0'))
        adv = SalaryAdvance.objects.get(pk=aid)
        self.assertEqual(adv.remaining, Decimal('2000'))
        self.assertEqual(Decimal(self.get('summary/me/', 'intern').json()['advance_remaining']), Decimal('2000'))
        self.assertEqual(Decimal(self.get('summary/admin/', 'admin').json()['advances_outstanding']), Decimal('2000'))
        # Reopening gives the recovery back.
        self.assertEqual(self.post('runs/reopen/', 'admin', {'month': f'{THIS_MONTH:%Y-%m}', 'reason': 'Correction'}).status_code, 200)
        adv.refresh_from_db()
        self.assertEqual(adv.remaining, Decimal('12000'))

    def test_adjustment_needs_note_and_joining_mid_month(self):
        e = self.emps['trainer']
        e.date_of_joining = LAST_MONTH + timedelta(days=10)  # joined on the 11th: 10 days unpaid
        e.save()
        self.set_salary('trainer', 30000)
        r = self.post('runs/prepare/', 'admin', {'month': f'{LAST_MONTH:%Y-%m}'})
        slip = next(p for p in r.json()['payslips'] if p['employee'] == e.id)
        self.assertEqual(Decimal(slip['not_joined_days']), Decimal('10'))
        self.assertEqual(Decimal(slip['net_pay']), Decimal('20000'))
        url = f"/api/v1/payroll/payslips/{slip['id']}/"
        bad = self.client.patch(url, {'other_addition': '500'}, content_type='application/json', **self.auth('admin'))
        self.assertEqual(bad.status_code, 400)
        ok = self.client.patch(url, {'other_addition': '500', 'adjustment_note': 'Bonus'}, content_type='application/json', **self.auth('admin'))
        self.assertEqual(ok.status_code, 200, ok.content)
        self.assertEqual(Payslip.objects.get(pk=slip['id']).net_pay, Decimal('20500'))
        self.assertEqual(self.client.patch(url, {'other_addition': '1', 'adjustment_note': 'x'}, content_type='application/json',
                                           **self.auth('intern')).status_code, 404)


class PayrollGapTest(PayrollTest):
    """Logic-gap fixes (owner: "fix all", 3 Dec 2026)."""

    def slip_for(self, payload, role):
        return next(p for p in payload['payslips'] if p['employee'] == self.emps[role].id)

    def test_absent_and_half_day_cut_pay(self):
        from apps.attendance.models import AttendanceRecord
        self.set_salary('intern', 30000)
        AttendanceRecord.objects.create(employee=self.emps['intern'], date=LAST_MONTH + timedelta(days=3), status='ABSENT')
        AttendanceRecord.objects.create(employee=self.emps['intern'], date=LAST_MONTH + timedelta(days=4), status='HALF_DAY',
                                        check_in_time='09:30')
        # Sundays and holidays are always paid (owner, 3 Dec 2026): Absent on them is not Loss of Pay.
        from apps.attendance.models import Holiday
        sunday = LAST_MONTH + timedelta(days=(6 - LAST_MONTH.weekday()) % 7)
        hol = sunday + timedelta(days=1)
        Holiday.objects.create(date=hol, name='Test holiday')
        for d in (sunday, hol):
            AttendanceRecord.objects.update_or_create(employee=self.emps['intern'], date=d, defaults={'status': 'ABSENT'})
        slip = self.slip_for(self.post('runs/prepare/', 'admin', {'month': f'{LAST_MONTH:%Y-%m}'}).json(), 'intern')
        expected = Decimal('1.5') - sum((Decimal('1') if d == LAST_MONTH + timedelta(days=3) else Decimal('0.5'))
                                        for d in (LAST_MONTH + timedelta(days=3), LAST_MONTH + timedelta(days=4)) if d in (sunday, hol))
        self.assertEqual(Decimal(slip['lop_days']), expected)

    def test_paid_up_to_last_working_day(self):
        self.set_salary('trainer', 31000)
        e = self.emps['trainer']
        e.employment_status = 'RESIGNED'
        e.last_working_day = LAST_MONTH + timedelta(days=19)   # worked the 1st to the 20th
        e.save()
        payload = self.post('runs/prepare/', 'admin', {'month': f'{LAST_MONTH:%Y-%m}'}).json()
        slip = self.slip_for(payload, 'trainer')
        month_days = (THIS_MONTH - timedelta(days=1)).day
        self.assertEqual(Decimal(slip['after_leaving_days']), Decimal(month_days - 20))
        # Not in this month's payroll any more.
        payload = self.post('runs/prepare/', 'admin', {'month': f'{THIS_MONTH:%Y-%m}'}).json()
        self.assertFalse(any(p['employee'] == e.id for p in payload['payslips']))

    def test_change_after_finalise_comes_back_as_arrears(self):
        self.set_salary('intern', 30000)
        d = LAST_MONTH + timedelta(days=2)
        lv = LeaveRequest.objects.create(employee=self.emps['intern'], leave_type=self.cl, start_date=d, end_date=d,
                                         total_days=1, reason='x', status='APPROVED', lop_dates=[str(d)])
        self.post('runs/prepare/', 'admin', {'month': f'{LAST_MONTH:%Y-%m}'})
        self.post('runs/finalize/', 'admin', {'month': f'{LAST_MONTH:%Y-%m}'})
        # After finalising, the LOP day is revoked (they came to work): 1,000 is paid back next month.
        lv.revoked_dates = [str(d)]
        lv.save()
        slip = self.slip_for(self.post('runs/prepare/', 'admin', {'month': f'{THIS_MONTH:%Y-%m}'}).json(), 'intern')
        self.assertEqual(Decimal(slip['arrears_amount']), Decimal('1000'))
        self.assertEqual(Decimal(slip['net_pay']), Decimal('31000'))
        self.post('runs/finalize/', 'admin', {'month': f'{THIS_MONTH:%Y-%m}'})
        old = Payslip.objects.get(run__month=LAST_MONTH, employee=self.emps['intern'])
        self.assertEqual(old.lop_settled, Decimal('0'))   # settled: not paid back twice

    def test_advance_over_salary_and_admins_own_advance(self):
        self.set_salary('intern', 10000)
        aid = self.post('advances/', 'intern', {'amount': '15000', 'reason': 'Fees'}).json()['id']
        r = self.post(f'advances/{aid}/approve/', 'admin')
        self.assertEqual(r.status_code, 400)
        self.assertIn('advance_over_salary', str(r.json()))
        self.assertEqual(self.post(f'advances/{aid}/approve/', 'admin', {'confirm_over': True}).status_code, 200)
        # 9 Dec 2026: the Admin's own advance is recorded as approved at once; the Director never sees it
        # and decides no advances.
        self.set_salary('admin', 20000)
        r = self.post('advances/', 'admin', {'amount': '2000', 'reason': 'Rent'})
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()['status'], 'APPROVED')
        self.assertTrue(r.json()['recover_from'])
        self.assertNotIn(r.json()['id'], [a['id'] for a in self.get('advances/', 'director').json()])
        other = self.post('advances/', 'trainer', {'amount': '100', 'reason': 'x'}).json()['id']
        self.assertEqual(self.post(f'advances/{other}/approve/', 'director').status_code, 403)


class SalarySlipTest(PayrollTest):
    """Salary slip layout (owner, 4 Dec 2026): earnings parts = composite pay; extras; deductions; net pay."""

    def test_components_extras_deductions_and_net(self):
        r = self.post('salaries/', 'admin', {'employee': self.emps['intern'].id, 'effective_from': '2024-01-01',
                                              'basic': '15000', 'hra': '6000', 'conveyance': '1600', 'other_allowance': '7400',
                                              'pf': '1800', 'professional_tax': '200', 'health_insurance': '300'})
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(Decimal(r.json()['monthly_salary']), Decimal('30000'))   # total earnings
        self.assertEqual(Decimal(r.json()['consolidated_pay']), Decimal('27700'))  # after PF 1,800 + PT 200 + health 300
        d = LAST_MONTH + timedelta(days=2)
        LeaveRequest.objects.create(employee=self.emps['intern'], leave_type=self.cl, start_date=d, end_date=d,
                                    total_days=1, reason='x', status='APPROVED', lop_dates=[str(d)])
        slip = next(p for p in self.post('runs/prepare/', 'admin', {'month': f'{LAST_MONTH:%Y-%m}'}).json()['payslips']
                    if p['employee'] == self.emps['intern'].id)
        url = f"/api/v1/payroll/payslips/{slip['id']}/"
        r = self.client.patch(url, {'overtime_hours': '4', 'overtime_rate': '250', 'bonus': '2000'},
                              content_type='application/json', **self.auth('admin'))
        self.assertEqual(r.status_code, 200, r.content)
        p = Payslip.objects.get(pk=slip['id'])
        self.assertEqual(p.overtime_amount, Decimal('1000'))
        self.assertEqual(p.gross_pay, Decimal('33000'))              # 30,000 + 1,000 overtime + 2,000 bonus
        self.assertEqual(p.lop_amount, Decimal('1000'))              # 30,000 / 30 x 1 day
        self.assertEqual(p.total_deductions, Decimal('3300'))        # 1,000 LOP + 1,800 PF + 200 PT + 300 health
        self.assertEqual(p.net_pay, Decimal('29700'))
        # Pay details: Admin only, account masked on the slip; the person sees their own.
        self.assertEqual(self.post('pay-details/', 'intern', {'employee': self.emps['intern'].id, 'pan': 'ABCDE1234F'}).status_code, 403)
        r = self.post('pay-details/', 'admin', {'employee': self.emps['intern'].id, 'pan': 'abcde1234f', 'bank_account': '123456789012',
                                                'ifsc': 'SBIN0001234', 'bank_name': 'SBI', 'payment_type': 'BANK'})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['pan'], 'ABCDE1234F')
        self.assertEqual(self.post('pay-details/', 'admin', {'employee': self.emps['intern'].id, 'pan': 'BAD'}).status_code, 400)
        self.post('runs/finalize/', 'admin', {'month': f'{LAST_MONTH:%Y-%m}'})
        mine = self.get('summary/me/', 'intern').json()
        self.assertEqual(mine['payslips'][0]['master']['bank_account'], 'XXXX9012')
        self.assertEqual(mine['structure']['basic'], '15000.00')


class SelfPayDetailsTest(PayrollTest):
    def test_employee_gives_own_details_admin_sees_them(self):
        r = self.post('pay-details/mine/', 'intern', {'bank_name': 'SBI', 'bank_account': '1234567890', 'ifsc': 'sbin0001234',
                                                      'pan': 'abcde1234f', 'payment_type': 'BANK'})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(r.json()['updated_by_self'])
        self.assertEqual(self.post('pay-details/mine/', 'intern', {'ifsc': 'WRONG'}).status_code, 400)
        mine = self.get('pay-details/mine/', 'intern').json()
        self.assertEqual(mine['ifsc'], 'SBIN0001234')
        seen = self.get(f"pay-details/?employee={self.emps['intern'].id}", 'admin').json()
        self.assertEqual(seen['bank_account'], '1234567890')
        self.assertEqual(self.get(f"pay-details/?employee={self.emps['intern'].id}", 'director').status_code, 403)
        from apps.notifications.models import Notification
        self.assertTrue(Notification.objects.filter(recipient=self.emps['admin'].user, category='PAYROLL').exists())
