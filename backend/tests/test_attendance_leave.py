"""Access and business rules for Attendance and Leave (owner request, 17 Nov 2026).

- Attendance register: Director/Admin see everyone; others see only their own records.
- Check-in/out: always for the logged-in person.
- Corrections: Director/Admin only, reason required.
- Leave: everyone applies for themselves; only Director/Admin approve/reject; never their own;
  days counted by the server excluding Sundays; no double approval; rejection needs remarks.
"""
from datetime import date
from decimal import Decimal

from django.test import TestCase, Client

from apps.accounts.models import User
from apps.employees.models import Department, Designation, Employee
from apps.attendance.models import AttendanceRecord
from apps.leave.models import LeaveType, LeaveBalance, LeaveRequest

PASSWORD = 'AgenticX@2026'
SAT, SUN, MON = date(2027, 3, 6), date(2027, 3, 7), date(2027, 3, 8)


class AttendanceLeaveRulesTest(TestCase):
    def setUp(self):
        self.client = Client()
        dept = Department.objects.create(name='Ops', code='DEPT-OPS')
        desig = Designation.objects.create(title='Staff', code='DES-STF', department=dept)
        self.cl = LeaveType.objects.create(name='Casual Leave', code='CL')

        self.emps = {}
        for i, role in enumerate(['director', 'admin', 'manager', 'trainer', 'receptionist', 'intern'], start=1):
            user = User.objects.create_user(username=role, email=f'{role}@agenticx.co.in', password=PASSWORD, role=role)
            emp = Employee.objects.create(
                employee_id=f'AKSKL0200{i}', user=user, full_name=role.title(), email=user.email,
                date_of_joining=date(2024, 1, 1), department=dept, designation=desig,
            )
            LeaveBalance.objects.create(employee=emp, leave_type=self.cl, year=2027, allocated_days=Decimal('5'))
            self.emps[role] = emp

        # One attendance record for every employee.
        for emp in self.emps.values():
            AttendanceRecord.objects.create(employee=emp, date=date(2026, 11, 2), status='PRESENT')

    def auth(self, role):
        resp = self.client.post('/api/v1/auth/login/', {'email': f'{role}@agenticx.co.in', 'password': PASSWORD},
                                content_type='application/json')
        return {'HTTP_AUTHORIZATION': f"Token {resp.json()['token']}"}

    def results(self, resp):
        data = resp.json()
        return data.get('results', data) if isinstance(data, dict) else data

    def apply(self, role, start=SAT, end=MON, reason='Family function'):
        return self.client.post('/api/v1/leave-mgmt/requests/', {
            'leave_type': self.cl.id, 'start_date': str(start), 'end_date': str(end), 'reason': reason,
        }, content_type='application/json', **self.auth(role))

    def test_leave_cannot_be_applied_for_past_dates(self):
        from django.utils import timezone
        from datetime import timedelta
        past = timezone.localdate() - timedelta(days=3)
        r = self.apply('intern', start=past, end=past + timedelta(days=4))
        self.assertEqual(r.status_code, 400)
        self.assertIn('past date', r.json()['detail'])

    # ---------- Attendance ----------

    def test_register_visible_to_director_and_admin_only(self):
        # Owner, 9 Dec 2026: the Admin sees everyone; the Director sees everyone except the Admin.
        for role, n in [('director', 5), ('admin', 6)]:
            rows = self.results(self.client.get('/api/v1/attendance-mgmt/records/', **self.auth(role)))
            self.assertEqual(len(rows), n, role)
        for role in ['manager', 'trainer', 'receptionist', 'intern']:
            rows = self.results(self.client.get('/api/v1/attendance-mgmt/records/', **self.auth(role)))
            self.assertEqual(len(rows), 1, role)
            self.assertEqual(rows[0]['employee'], self.emps[role].id)

    def test_attendance_cannot_be_created_or_edited_directly(self):
        h = self.auth('intern')
        rec = AttendanceRecord.objects.get(employee=self.emps['intern'])
        self.assertEqual(self.client.post('/api/v1/attendance-mgmt/records/', {}, content_type='application/json', **h).status_code, 405)
        self.assertEqual(self.client.patch(f'/api/v1/attendance-mgmt/records/{rec.id}/', {'status': 'ABSENT'}, content_type='application/json', **h).status_code, 405)

    def test_check_in_is_always_for_self(self):
        h = self.auth('intern')
        resp = self.client.post('/api/v1/attendance-mgmt/records/check-in/', {'employee_id': self.emps['trainer'].id},
                                content_type='application/json', **h)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['employee'], self.emps['intern'].id)
        again = self.client.post('/api/v1/attendance-mgmt/records/check-in/', {}, content_type='application/json', **h)
        self.assertEqual(again.status_code, 400)
        out = self.client.post('/api/v1/attendance-mgmt/records/check-out/', {}, content_type='application/json', **h)
        self.assertEqual(out.status_code, 200)
        out_again = self.client.post('/api/v1/attendance-mgmt/records/check-out/', {}, content_type='application/json', **h)
        self.assertEqual(out_again.status_code, 400)

    def test_corrections_director_admin_only_with_reason(self):
        rec = AttendanceRecord.objects.get(employee=self.emps['intern'])
        url = f'/api/v1/attendance-mgmt/records/{rec.id}/correction/'
        self.assertEqual(self.client.post(url, {'status': 'ABSENT', 'correction_notes': 'x'}, content_type='application/json', **self.auth('manager')).status_code, 403)
        self.assertEqual(self.client.post(url, {'status': 'ABSENT'}, content_type='application/json', **self.auth('admin')).status_code, 400)
        self.assertEqual(self.client.post(url, {'status': 'NONSENSE', 'correction_notes': 'x'}, content_type='application/json', **self.auth('admin')).status_code, 400)
        ok = self.client.post(url, {'status': 'ABSENT', 'correction_notes': 'Was not in office'}, content_type='application/json', **self.auth('admin'))
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json()['status'], 'ABSENT')
        self.assertIn('Was not in office', ok.json()['correction_notes'])

    def test_attendance_csv_director_admin_only(self):
        self.assertEqual(self.client.get('/api/v1/analytics/export/attendance/', **self.auth('manager')).status_code, 403)
        self.assertEqual(self.client.get('/api/v1/analytics/export/attendance/', **self.auth('admin')).status_code, 200)

    # ---------- Leave ----------

    def test_apply_is_for_self_and_days_skip_sunday(self):
        resp = self.client.post('/api/v1/leave-mgmt/requests/', {
            'employee': self.emps['trainer'].id, 'total_days': 9, 'status': 'APPROVED',
            'leave_type': self.cl.id, 'start_date': str(SAT), 'end_date': str(MON), 'reason': 'Trip',
        }, content_type='application/json', **self.auth('intern'))
        self.assertEqual(resp.status_code, 201, resp.content)
        body = resp.json()
        self.assertEqual(body['employee'], self.emps['intern'].id)
        self.assertEqual(Decimal(body['total_days']), Decimal('2'))  # Sat + Mon, Sunday skipped
        self.assertEqual(body['status'], 'PENDING')

    def test_apply_validations(self):
        self.assertEqual(self.apply('intern', start=MON, end=SAT).status_code, 400)          # end before start
        self.assertEqual(self.apply('intern', start=SUN, end=SUN).status_code, 400)          # only a Sunday
        self.assertEqual(self.apply('intern', start=date(2027, 3, 1), end=date(2027, 3, 13)).status_code, 400)  # 11 days > 5 balance
        self.assertEqual(self.apply('intern').status_code, 201)
        self.assertEqual(self.apply('intern', start=MON, end=MON).status_code, 400)          # overlaps

    def test_others_requests_hidden_from_non_management(self):
        self.apply('intern')
        self.apply('trainer')
        rows = self.results(self.client.get('/api/v1/leave-mgmt/requests/', **self.auth('intern')))
        self.assertEqual(len(rows), 1)
        rows = self.results(self.client.get('/api/v1/leave-mgmt/requests/', **self.auth('manager')))
        self.assertEqual(len(rows), 0)
        rows = self.results(self.client.get('/api/v1/leave-mgmt/requests/', **self.auth('admin')))
        self.assertEqual(len(rows), 2)

    def test_only_director_admin_approve_and_never_own(self):
        req_id = self.apply('intern').json()['id']
        for role in ['manager', 'trainer', 'receptionist', 'intern']:
            r = self.client.post(f'/api/v1/leave-mgmt/requests/{req_id}/approve/', {}, content_type='application/json', **self.auth(role))
            self.assertIn(r.status_code, (403, 404), role)

        # Owner, 9 Dec 2026: the Director's leave is approved by the Admin only (never by themselves);
        # the Admin's own leave needs no approval at all.
        own_id = self.apply('director').json()['id']
        self.assertEqual(self.client.post(f'/api/v1/leave-mgmt/requests/{own_id}/approve/', {}, content_type='application/json', **self.auth('director')).status_code, 403)
        self.assertEqual(self.client.post(f'/api/v1/leave-mgmt/requests/{own_id}/approve/', {}, content_type='application/json', **self.auth('admin')).status_code, 200)

    def test_approval_deducts_once_and_marks_working_days(self):
        req_id = self.apply('intern').json()['id']
        url = f'/api/v1/leave-mgmt/requests/{req_id}/approve/'
        self.assertEqual(self.client.post(url, {}, content_type='application/json', **self.auth('director')).status_code, 200)
        self.assertEqual(self.client.post(url, {}, content_type='application/json', **self.auth('director')).status_code, 400)
        bal = LeaveBalance.objects.get(employee=self.emps['intern'], leave_type=self.cl, year=2027)
        self.assertEqual(bal.used_days, Decimal('2'))
        leave_days = set(AttendanceRecord.objects.filter(employee=self.emps['intern'], status='LEAVE').values_list('date', flat=True))
        self.assertEqual(leave_days, {SAT, MON})

    def test_revoke_returns_days_partially_then_fully(self):
        req_id = self.apply('intern').json()['id']           # SAT + MON = 2 days
        self.client.post(f'/api/v1/leave-mgmt/requests/{req_id}/approve/', {}, content_type='application/json', **self.auth('director'))
        url = f'/api/v1/leave-mgmt/requests/{req_id}/revoke/'
        bal = lambda: LeaveBalance.objects.get(employee=self.emps['intern'], leave_type=self.cl, year=2027).used_days
        # Only Director/Admin, and a reason is required.
        self.assertIn(self.client.post(url, {'reason': 'x'}, content_type='application/json', **self.auth('intern')).status_code, (403, 404))
        self.assertEqual(self.client.post(url, {}, content_type='application/json', **self.auth('director')).status_code, 400)
        # Revoke one day: 1 day back, leave stays approved for the other day.
        r = self.client.post(url, {'dates': [str(SAT)], 'reason': 'Came to work'}, content_type='application/json', **self.auth('admin'))
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['status'], 'APPROVED')
        self.assertEqual(Decimal(str(r.json()['total_days'])), Decimal('1'))
        self.assertEqual(bal(), Decimal('1'))
        self.assertFalse(AttendanceRecord.objects.filter(employee=self.emps['intern'], date=SAT, status='LEAVE').exists())
        # Same day again is refused; the rest revokes the whole leave.
        self.assertEqual(self.client.post(url, {'dates': [str(SAT)], 'reason': 'again'}, content_type='application/json', **self.auth('director')).status_code, 400)
        r = self.client.post(url, {'reason': 'Came both days'}, content_type='application/json', **self.auth('director'))
        self.assertEqual(r.json()['status'], 'REVOKED')
        self.assertEqual(bal(), Decimal('0'))

    def test_check_in_on_leave_day_returns_that_day(self):
        from django.utils import timezone
        today = timezone.localdate()
        if today.weekday() == 6:
            return  # Sunday is never a leave day
        bal = LeaveBalance.objects.create(employee=self.emps['trainer'], leave_type=self.cl, year=today.year, allocated_days=Decimal('5'), used_days=Decimal('1'))
        lr = LeaveRequest.objects.create(employee=self.emps['trainer'], leave_type=self.cl, start_date=today, end_date=today,
                                         total_days=Decimal('1'), reason='x', status='APPROVED')
        AttendanceRecord.objects.update_or_create(employee=self.emps['trainer'], date=today, defaults={'status': 'LEAVE'})
        url = '/api/v1/attendance-mgmt/records/check-in/'
        r = self.client.post(url, {}, content_type='application/json', **self.auth('trainer'))
        self.assertEqual(r.json().get('code'), 'on_leave')
        r = self.client.post(url, {'revoke_leave': True}, content_type='application/json', **self.auth('trainer'))
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['status'], 'PRESENT')
        bal.refresh_from_db(); lr.refresh_from_db()
        self.assertEqual(bal.used_days, Decimal('0'))
        self.assertEqual(lr.status, 'REVOKED')

    def test_reject_needs_remarks_and_cancel_own_pending(self):
        req_id = self.apply('intern').json()['id']
        url = f'/api/v1/leave-mgmt/requests/{req_id}/reject/'
        self.assertEqual(self.client.post(url, {}, content_type='application/json', **self.auth('admin')).status_code, 400)
        self.assertEqual(self.client.post(url, {'remarks': 'Batch exam week'}, content_type='application/json', **self.auth('admin')).status_code, 200)

        req2 = self.apply('trainer').json()['id']
        self.assertEqual(self.client.post(f'/api/v1/leave-mgmt/requests/{req2}/cancel/', {}, content_type='application/json', **self.auth('trainer')).status_code, 200)
        self.assertEqual(LeaveRequest.objects.get(id=req2).status, 'CANCELLED')

    def test_requests_cannot_be_edited_or_deleted(self):
        req_id = self.apply('intern').json()['id']
        h = self.auth('intern')
        self.assertEqual(self.client.patch(f'/api/v1/leave-mgmt/requests/{req_id}/', {'status': 'APPROVED'}, content_type='application/json', **h).status_code, 405)
        self.assertEqual(self.client.delete(f'/api/v1/leave-mgmt/requests/{req_id}/', **h).status_code, 403)  # staff can't delete

    def test_delete_undoes_approved_leave(self):
        # owner, 9 Dec 2026: Director/Admin delete; approved days go back and LEAVE marks are removed
        req_id = self.apply('intern').json()['id']
        self.client.post(f'/api/v1/leave-mgmt/requests/{req_id}/approve/', {}, content_type='application/json', **self.auth('director'))
        bal = lambda: LeaveBalance.objects.get(employee=self.emps['intern'], leave_type=self.cl, year=2027).used_days
        self.assertEqual(bal(), Decimal('2'))
        self.assertEqual(self.client.delete(f'/api/v1/leave-mgmt/requests/{req_id}/', **self.auth('director')).status_code, 204)
        self.assertFalse(LeaveRequest.objects.filter(id=req_id).exists())
        self.assertEqual(bal(), Decimal('0'))
        self.assertFalse(AttendanceRecord.objects.filter(employee=self.emps['intern'], status='LEAVE').exists())
        # the Director can't delete their own; the Admin can
        own = self.apply('director').json()['id']
        self.assertEqual(self.client.delete(f'/api/v1/leave-mgmt/requests/{own}/', **self.auth('director')).status_code, 403)
        self.assertEqual(self.client.delete(f'/api/v1/leave-mgmt/requests/{own}/', **self.auth('admin')).status_code, 204)

    def test_balances_own_only_and_read_only_for_staff(self):
        rows = self.results(self.client.get('/api/v1/leave-mgmt/balances/', **self.auth('intern')))
        self.assertEqual(len(rows), 1)
        bal_id = rows[0]['id']
        self.assertEqual(self.client.patch(f'/api/v1/leave-mgmt/balances/{bal_id}/', {'allocated_days': 99}, content_type='application/json', **self.auth('intern')).status_code, 403)
        rows = self.results(self.client.get('/api/v1/leave-mgmt/balances/', **self.auth('admin')))
        self.assertEqual(len(rows), 6)

    def test_balance_changes_only_on_approval(self):
        """Owner's example: 12 CL; rejected or pending -> still 12; approved 1 day -> 11."""
        bal = LeaveBalance.objects.get(employee=self.emps['intern'], leave_type=self.cl, year=2027)
        bal.allocated_days = Decimal('12'); bal.save()

        def remaining():
            rows = self.results(self.client.get('/api/v1/leave-mgmt/balances/?mine=1&year=2027', **self.auth('intern')))
            return Decimal(str(rows[0]['remaining_days']))

        req1 = self.apply('intern', start=MON, end=MON).json()['id']
        self.assertEqual(remaining(), Decimal('12'))  # pending: no change
        self.client.post(f'/api/v1/leave-mgmt/requests/{req1}/reject/', {'remarks': 'Exam week'},
                         content_type='application/json', **self.auth('admin'))
        self.assertEqual(remaining(), Decimal('12'))  # rejected: no change

        req2 = self.apply('intern', start=MON, end=MON).json()['id']
        self.client.post(f'/api/v1/leave-mgmt/requests/{req2}/approve/', {},
                         content_type='application/json', **self.auth('admin'))
        self.assertEqual(remaining(), Decimal('11'))  # approved: reduced by 1
