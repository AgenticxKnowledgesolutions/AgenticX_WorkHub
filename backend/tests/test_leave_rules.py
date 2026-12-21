"""Leave rules (owner, 1 Dec 2026): monthly Casual Leave with carry-forward up to 3, compensatory
off granted by Director/Admin and used in the same month, work from home (no weekly limit since 16 Dec 2026)."""
from datetime import date, timedelta

from django.test import TestCase, Client
from django.utils import timezone

from apps.accounts.models import User
from apps.employees.models import Department, Designation, Employee
from apps.leave.models import LeaveType, LeaveRequest, CompOffCredit

PASSWORD = 'AgenticX@2026'
Y = timezone.localdate().year + 1  # a future year, so no "past date" refusals


class LeaveRulesTest(TestCase):
    def setUp(self):
        self.client = Client()
        dept = Department.objects.create(name='Ops', code='DEPT-OPS')
        desig = Designation.objects.create(title='Staff', code='DES-STF', department=dept)
        self.cl = LeaveType.objects.create(name='Casual Leave', code='CL', max_days_per_year=12)
        self.comp, _ = LeaveType.objects.get_or_create(code='COMP', defaults={'name': 'Compensatory Off', 'max_days_per_year': 0})
        self.sick = LeaveType.objects.create(name='Sick Leave', code='SL', is_active=False)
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

    def apply(self, start, end=None, lt=None, role='intern'):
        return self.client.post('/api/v1/leave-mgmt/requests/', {
            'leave_type': (lt or self.cl).id, 'start_date': str(start), 'end_date': str(end or start), 'reason': 'Personal',
        }, content_type='application/json', **self.auth(role))

    def workdays(self, month, n, from_day=1):
        out, d = [], date(Y, month, from_day)
        while len(out) < n:
            if d.weekday() != 6:
                out.append(d)
            d += timedelta(days=1)
        return out

    # ---------- Casual Leave ----------
    def test_january_has_only_one(self):
        d = self.workdays(1, 2, from_day=5)
        self.assertEqual(self.apply(d[0], d[1]).status_code, 400)
        self.assertEqual(self.apply(d[0]).status_code, 201)

    def test_carry_forward_up_to_three(self):
        # Jan and Feb unused -> March has 3.
        d = self.workdays(3, 3, from_day=2)
        r = self.apply(d[0], d[-1])
        self.assertEqual(r.status_code, 201, r.content)
        # March used all 3 -> April only has its own 1.
        a = self.workdays(4, 2, from_day=6)
        self.assertEqual(self.apply(a[0], a[1]).status_code, 400)
        self.assertEqual(self.apply(a[0]).status_code, 201)

    def test_never_more_than_three_at_once(self):
        # Nothing used Jan-Apr: April still has at most 3 (one lapses), not 4.
        a = self.workdays(4, 4, from_day=6)
        self.assertEqual(self.apply(a[0], a[3]).status_code, 400)
        self.assertEqual(self.apply(a[0], a[2]).status_code, 201)

    def test_switched_off_types_cannot_be_applied(self):
        self.assertEqual(self.apply(self.workdays(5, 1)[0], lt=self.sick).status_code, 400)
        types = self.client.get('/api/v1/leave-mgmt/types/', **self.auth('intern')).json()
        codes = {t['code'] for t in types.get('results', types)}
        self.assertEqual(codes, {'CL', 'COMP'})

    def test_summary(self):
        s = self.client.get('/api/v1/leave-mgmt/requests/summary/', **self.auth('intern')).json()
        today = timezone.localdate()
        self.assertEqual(s['cl']['this_month']['month'], today.month)
        self.assertLessEqual(s['cl']['this_month']['available'], 3)
        self.assertIsNone(s['wfh']['limit'])   # no weekly limit since 16 Dec 2026

    # ---------- Loss of Pay ----------
    def test_extra_days_as_loss_of_pay(self):
        # Feb has 2 CL (Jan unused). Asking for 4 days: refused first, with the split offered.
        d = self.workdays(2, 4, from_day=2)
        r = self.apply(d[0], d[-1])
        self.assertEqual(r.status_code, 400)
        self.assertIn('Loss of Pay', str(r.json()))
        r = self.client.post('/api/v1/leave-mgmt/requests/', {
            'leave_type': self.cl.id, 'start_date': str(d[0]), 'end_date': str(d[-1]), 'reason': 'Family', 'allow_lop': True,
        }, content_type='application/json', **self.auth('intern'))
        self.assertEqual(r.status_code, 201, r.content)
        body = r.json()
        self.assertEqual(body['lop_days'], 2)
        self.assertEqual(body['lop_dates'], [str(d[2]), str(d[3])])   # the later days are unpaid
        ok = self.client.post(f"/api/v1/leave-mgmt/requests/{body['id']}/approve/", {}, content_type='application/json', **self.auth('director'))
        self.assertEqual(ok.status_code, 200, ok.content)
        # March: Feb used all its CL, so March has only its own 1 (LOP days don't count as CL used).
        m = self.workdays(3, 2, from_day=2)
        self.assertEqual(self.apply(m[0], m[1]).status_code, 400)
        self.assertEqual(self.apply(m[0]).status_code, 201)

    # ---------- Half day ----------
    def half(self, day, which='FIRST', allow_lop=False):
        body = {'leave_type': self.cl.id, 'start_date': str(day), 'end_date': str(day), 'reason': 'Doctor', 'half_day': which}
        if allow_lop:
            body['allow_lop'] = True
        return self.client.post('/api/v1/leave-mgmt/requests/', body, content_type='application/json', **self.auth('intern'))

    def test_half_day_counts_half(self):
        d = self.workdays(1, 3, from_day=5)        # January: 1 CL
        r = self.half(d[0])
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(float(r.json()['total_days']), 0.5)
        self.assertEqual(self.half(d[0], 'SECOND').status_code, 201)   # other half of the same day is fine
        self.assertEqual(self.half(d[0], 'SECOND').status_code, 400)   # same half twice is not
        # 1 CL used up by two halves -> another half day needs LOP.
        self.assertEqual(self.half(d[1]).status_code, 400)
        r = self.half(d[1], allow_lop=True)
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()['lop_days'], 0.5)
        # A half day must be one date.
        bad = self.client.post('/api/v1/leave-mgmt/requests/', {'leave_type': self.cl.id, 'start_date': str(d[1]), 'end_date': str(d[2]),
                                                                 'reason': 'x', 'half_day': 'FIRST'}, content_type='application/json', **self.auth('intern'))
        self.assertEqual(bad.status_code, 400)

    def test_cancelling_frees_cl_and_lop_turns_back_to_cl(self):
        # Feb has 2 CL. Apply 2 days (pending), then a half day -> LOP. Cancel the 2 days:
        # the half day becomes Casual Leave and 1.5 CL is left.
        d = self.workdays(2, 3, from_day=2)
        two = self.apply(d[0], d[1]).json()['id']
        h = self.half(d[2], allow_lop=True).json()
        self.assertEqual(h['lop_days'], 0.5)
        r = self.client.post(f'/api/v1/leave-mgmt/requests/{two}/cancel/', {}, content_type='application/json', **self.auth('intern'))
        self.assertEqual(r.status_code, 200, r.content)
        half = LeaveRequest.objects.get(pk=h['id'])
        self.assertEqual(half.lop_dates, [])
        from apps.leave import rules
        months, _ = rules.cl_plan(self.emps['intern'], Y)
        self.assertEqual(months[1]['remaining'], 1.5)

    def test_cl_then_comp_off_then_lop_and_month_wise(self):
        # Owner, 2 Dec 2026: 2 CL + 1 comp-off, asking for 4 days -> 2 CL + 1 Comp-off + 1 LOP.
        from apps.leave import rules
        me = self.emps['intern']
        CompOffCredit.objects.create(employee=me, earned_on=date(Y, 2, 1), reason='Worked on Sunday')
        d = self.workdays(2, 4, from_day=2)
        r = self.apply(d[0], d[-1])
        self.assertEqual(r.status_code, 400)
        self.assertIn('Compensatory Off', str(r.json()))
        r = self.client.post('/api/v1/leave-mgmt/requests/', {
            'leave_type': self.cl.id, 'start_date': str(d[0]), 'end_date': str(d[-1]), 'reason': 'Family', 'allow_lop': True,
        }, content_type='application/json', **self.auth('intern'))
        self.assertEqual(r.status_code, 201, r.content)
        body = r.json()
        self.assertEqual(body['comp_dates'], [str(d[2])])
        self.assertEqual(body['lop_dates'], [str(d[3])])
        ok = self.client.post(f"/api/v1/leave-mgmt/requests/{body['id']}/approve/", {}, content_type='application/json', **self.auth('director'))
        self.assertEqual(ok.status_code, 200, ok.content)
        feb = rules.leave_by_month(me, Y)[1]
        self.assertEqual((feb['cl'], feb['comp'], feb['lop'], feb['total']), (2, 1, 1, 4))
        # The comp-off is now used: it can't be removed.
        credit = CompOffCredit.objects.get(employee=me)
        self.assertEqual(self.client.delete(f'/api/v1/leave-mgmt/comp-offs/{credit.id}/', **self.auth('director')).status_code, 400)

    def test_freed_comp_off_turns_lop_back(self):
        from apps.leave import rules
        me = self.emps['intern']
        CompOffCredit.objects.create(employee=me, earned_on=date(Y, 2, 1), reason='Worked on Sunday')
        d = self.workdays(2, 4, from_day=2)
        first = self.client.post('/api/v1/leave-mgmt/requests/', {   # 2 CL + 1 comp-off
            'leave_type': self.cl.id, 'start_date': str(d[0]), 'end_date': str(d[2]), 'reason': 'x', 'allow_lop': True,
        }, content_type='application/json', **self.auth('intern')).json()
        last = self.half(d[3], allow_lop=True).json()                 # nothing left -> LOP
        self.assertEqual(last['lop_days'], 0.5)
        self.client.post(f"/api/v1/leave-mgmt/requests/{first['id']}/cancel/", {}, content_type='application/json', **self.auth('intern'))
        last = LeaveRequest.objects.get(pk=last['id'])
        self.assertEqual(last.lop_dates, [])
        self.assertEqual(rules.leave_by_month(me, Y)[1]['pending'], 0.5)

    def test_half_day_approval_keeps_attendance_open(self):
        from apps.attendance.models import AttendanceRecord
        d = self.workdays(2, 1, from_day=3)[0]
        rid = self.half(d, 'SECOND').json()['id']
        r = self.client.post(f'/api/v1/leave-mgmt/requests/{rid}/approve/', {}, content_type='application/json', **self.auth('director'))
        self.assertEqual(r.status_code, 200, r.content)
        self.assertFalse(AttendanceRecord.objects.filter(employee=self.emps['intern'], date=d, status='LEAVE').exists())

    # ---------- Compensatory off ----------
    def test_comp_off_granted_by_director_admin_and_used_same_month(self):
        from apps.attendance.models import Holiday
        today = timezone.localdate()
        url = '/api/v1/leave-mgmt/comp-offs/'
        body = {'employee': self.emps['intern'].id, 'earned_on': str(today), 'reason': 'Worked on Sunday event'}
        if today.weekday() != 6:
            # A comp-off is only for an off day (2 Dec 2026): a normal working day is refused.
            self.assertEqual(self.client.post(url, body, content_type='application/json', **self.auth('admin')).status_code, 400)
            Holiday.objects.create(date=today, name='Test holiday')
        from apps.attendance.models import AttendanceRecord
        AttendanceRecord.objects.create(employee=self.emps['intern'], date=today, check_in_time='10:00', status='PRESENT')
        self.assertEqual(self.client.post(url, body, content_type='application/json', **self.auth('trainer')).status_code, 403)
        self.assertEqual(self.client.post(url, body, content_type='application/json', **self.auth('admin')).status_code, 201)
        self.assertEqual(self.client.post(url, body, content_type='application/json', **self.auth('director')).status_code, 400)  # same day twice
        # Use it: a working day later this month.
        day = today + timedelta(days=1)
        while day.weekday() == 6 and day.month == today.month:
            day += timedelta(days=1)
        if day.month != today.month:
            return
        self.assertEqual(self.apply(day, lt=self.comp).status_code, 201)
        # Only one earned -> a second comp-off day in the month is refused.
        other = day + timedelta(days=1)
        while other.weekday() == 6:
            other += timedelta(days=1)
        if other.month == today.month:
            self.assertEqual(self.apply(other, lt=self.comp).status_code, 400)

    def test_comp_off_cannot_be_used_in_another_month(self):
        CompOffCredit.objects.create(employee=self.emps['intern'], earned_on=timezone.localdate(), reason='x')
        later = self.workdays(6, 1)[0]   # June next year: different month
        self.assertEqual(self.apply(later, lt=self.comp).status_code, 400)

    # ---------- Work from home ----------
    def wfh(self, start, end=None, role='intern'):
        return self.client.post('/api/v1/leave-mgmt/wfh/', {'start_date': str(start), 'end_date': str(end or start), 'reason': 'Plumber visit'},
                                content_type='application/json', **self.auth(role))

    def test_wfh_no_weekly_limit_and_approval(self):
        monday = date(Y, 3, 1)
        while monday.weekday() != 0:
            monday += timedelta(days=1)
        r = self.wfh(monday, monday + timedelta(days=2))   # Mon-Wed = 3
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(self.wfh(monday + timedelta(days=3), monday + timedelta(days=4)).status_code, 201)   # 4th + 5th day: no limit now
        self.assertEqual(self.wfh(monday + timedelta(days=7)).status_code, 201)
        self.assertEqual(self.wfh(monday + timedelta(days=1)).status_code, 400)   # same day twice is still refused
        wid = r.json()['id']
        self.assertIn(self.client.post(f'/api/v1/leave-mgmt/wfh/{wid}/approve/', {}, content_type='application/json', **self.auth('trainer')).status_code, (403, 404))
        self.assertEqual(self.client.post(f'/api/v1/leave-mgmt/wfh/{wid}/approve/', {}, content_type='application/json', **self.auth('admin')).json()['status'], 'APPROVED')

    def test_leave_balance_tab(self):
        """Owner, 16 Dec 2026: Leave Balance tab. Director/Admin see everyone (Director not the Admin); staff only themselves."""
        url = '/api/v1/leave-mgmt/requests/balances/'
        names = lambda role: {r['employee_name'] for r in self.client.get(url, **self.auth(role)).json()['results']}
        self.assertEqual(names('admin'), {'Director', 'Admin', 'Trainer', 'Intern'})
        self.assertEqual(names('director'), {'Director', 'Trainer', 'Intern'})
        self.assertEqual(names('trainer'), {'Trainer'})
        row = self.client.get(url, **self.auth('intern')).json()['results'][0]
        for key in ('cl_available', 'comp_available', 'lop_year', 'pending_days', 'cl_used_year'):
            self.assertIn(key, row)

    def test_wfh_check_in_needs_a_request_for_today(self):
        today = timezone.localdate()
        if today.weekday() == 6:
            return
        url = '/api/v1/attendance-mgmt/records/check-in/'
        from datetime import time
        from unittest import mock
        r = self.client.post(url, {'is_wfh': True}, content_type='application/json', **self.auth('trainer'))
        self.assertEqual(r.json().get('code'), 'wfh_not_requested')
        with mock.patch('apps.leave.rules.wfh_today_deadline', return_value=time(23, 59, 59)):
            self.assertEqual(self.wfh(today, role='trainer').status_code, 201)   # applied in time the same day
        r = self.client.post(url, {'is_wfh': True}, content_type='application/json', **self.auth('trainer'))
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['status'], 'WFH')

    def test_wfh_today_timing_and_after_check_in(self):
        """Owner, 18 Dec 2026: WFH for today only up to 30 min before the start time and never after checking in;
        a used request can't be cancelled; rejecting after a WFH check-in leaves a note; no full-day leave after check-in."""
        from datetime import time
        from unittest import mock
        from apps.attendance.models import AttendanceRecord
        from apps.leave import rules
        today = timezone.localdate()
        if today.weekday() == 6:
            return
        self.assertEqual(rules.wfh_today_deadline(self.emps['intern']), time(9, 0))   # default 9:30 start
        with mock.patch('apps.leave.rules.wfh_today_deadline', return_value=time(0, 0, 1)):
            r = self.wfh(today)
            self.assertEqual(r.status_code, 400)
            self.assertEqual(r.json().get('code'), 'wfh_too_late')
            self.assertEqual(self.wfh(today, role='director').status_code, 201)   # Director/Admin: no time rule
        with mock.patch('apps.leave.rules.wfh_today_deadline', return_value=time(23, 59, 59)):
            wid = self.wfh(today).json()['id']
            url = '/api/v1/attendance-mgmt/records/check-in/'
            self.assertEqual(self.client.post(url, {'is_wfh': True}, content_type='application/json', **self.auth('intern')).status_code, 200)
            # used today: can't be cancelled
            r = self.client.post(f'/api/v1/leave-mgmt/wfh/{wid}/cancel/', {}, content_type='application/json', **self.auth('intern'))
            self.assertEqual(r.status_code, 400)
            # rejected after check-in: attendance stays WFH with a note
            r = self.client.post(f'/api/v1/leave-mgmt/wfh/{wid}/reject/', {'remarks': 'Needed in office'},
                                 content_type='application/json', **self.auth('admin'))
            self.assertEqual(r.status_code, 200, r.content)
            self.assertEqual(len(r.json()['worked_days']), 1)
            rec = AttendanceRecord.objects.get(employee=self.emps['intern'], date=today)
            self.assertEqual(rec.status, 'WFH')
            self.assertIn('rejected after checking in', rec.correction_notes)
            # trainer checks in at office, then tries WFH / full-day leave for today
            self.client.post(url, {'is_wfh': False}, content_type='application/json', **self.auth('trainer'))
            r = self.wfh(today, role='trainer')
            self.assertEqual(r.json().get('code'), 'wfh_after_check_in')
        self.assertEqual(self.apply(today, role='trainer').status_code, 400)
        r = self.client.post('/api/v1/leave-mgmt/requests/', {'leave_type': self.cl.id, 'start_date': str(today), 'end_date': str(today),
                                                              'reason': 'Going home', 'half_day': 'SECOND'},
                             content_type='application/json', **self.auth('trainer'))
        self.assertNotIn('already checked in', r.content.decode())   # an afternoon half day is still fine
        info = self.client.get('/api/v1/attendance-mgmt/records/today/', **self.auth('trainer')).json()['wfh']
        self.assertFalse(info['can_apply_today'])

    def test_revoked_days_can_be_applied_again(self):
        """Owner, 18 Dec 2026: leave 3 days, 2 revoked -> those 2 days can be applied for again (or WFH)."""
        d1, d2, d3, d4 = self.workdays(3, 4)
        r = self.apply(d1, d3, role='trainer')
        self.assertEqual(r.status_code, 201, r.content)
        lid = r.json()['id']
        ok = self.client.post(f'/api/v1/leave-mgmt/requests/{lid}/approve/', {}, content_type='application/json', **self.auth('director'))
        self.assertEqual(ok.status_code, 200, ok.content)
        rv = self.client.post(f'/api/v1/leave-mgmt/requests/{lid}/revoke/', {'dates': [str(d2), str(d3)], 'reason': 'Came in'},
                              content_type='application/json', **self.auth('director'))
        self.assertEqual(rv.status_code, 200, rv.content)
        self.assertEqual(self.apply(d1, role='trainer').status_code, 400)          # still on leave that day
        self.assertEqual(self.apply(d2, d3, role='trainer').status_code, 201)      # revoked days are free again
        self.assertEqual(self.wfh(d1, role='trainer').status_code, 400)

    def test_no_leave_on_wfh_days_and_partial_wfh_cancel(self):
        """Owner, 21 Dec 2026: leave is refused on a work-from-home day; a WFH request already used
        can still cancel its days ahead, so leave can then be applied."""
        d1, d2, d3 = self.workdays(3, 3)
        self.assertEqual(self.wfh(d1, d3, role='trainer').status_code, 201)
        r = self.apply(d2, role='trainer')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json().get('code'), 'wfh_on_leave_days')
        # partly used request: only the days after today are cancelled
        from unittest import mock
        from apps.attendance.models import AttendanceRecord
        from apps.leave.models import WFHRequest
        from datetime import time
        w = WFHRequest.objects.get(employee=self.emps['trainer'])
        AttendanceRecord.objects.create(employee=self.emps['trainer'], date=d1, status='WFH', check_in_time=time(9, 30))
        with mock.patch('django.utils.timezone.localdate', return_value=d1):
            r = self.client.post(f'/api/v1/leave-mgmt/wfh/{w.id}/cancel/', {}, content_type='application/json', **self.auth('trainer'))
        self.assertEqual(r.status_code, 200, r.content)
        w.refresh_from_db()
        self.assertEqual((w.status, w.end_date), ('PENDING', d1))
        self.assertEqual(self.apply(d2, role='trainer').status_code, 201)

    def test_wfh_no_past_dates(self):
        self.assertEqual(self.wfh(timezone.localdate() - timedelta(days=2)).status_code, 400)


class AdminDirectorLeaveTest(TestCase):
    """Owner, 9 Dec 2026: the Admin's leave/WFH needs no approval and is hidden from the Director;
    the Director asks the Admin; staff are approved by either."""
    setUp = LeaveRulesTest.setUp
    auth = LeaveRulesTest.auth
    apply = LeaveRulesTest.apply
    workdays = LeaveRulesTest.workdays

    def test_admin_leave_recorded_and_private(self):
        d = self.workdays(3, 1, from_day=2)[0]
        r = self.apply(d, role='admin')
        self.assertEqual(r.status_code, 201, r.content)
        lv = LeaveRequest.objects.get(employee=self.emps['admin'])
        self.assertEqual(lv.status, 'APPROVED')
        from apps.attendance.models import AttendanceRecord
        self.assertEqual(AttendanceRecord.objects.get(employee=self.emps['admin'], date=d).status, 'LEAVE')
        rows = self.client.get('/api/v1/leave-mgmt/requests/', **self.auth('director')).json()
        rows = rows.get('results', rows)
        self.assertFalse(any(x['employee'] == self.emps['admin'].id for x in rows))
        self.assertEqual(self.client.get(f'/api/v1/leave-mgmt/requests/{lv.id}/', **self.auth('director')).status_code, 404)
        # the Admin can return their own days (came to work)
        r = self.client.post(f'/api/v1/leave-mgmt/requests/{lv.id}/revoke/', {'reason': 'came in'},
                             content_type='application/json', **self.auth('admin'))
        self.assertEqual(r.status_code, 200, r.content)

    def test_admin_wfh_needs_no_approval(self):
        d = self.workdays(3, 1, from_day=2)[0]
        r = self.client.post('/api/v1/leave-mgmt/wfh/', {'start_date': str(d), 'end_date': str(d), 'reason': 'home'},
                             content_type='application/json', **self.auth('admin'))
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()['status'], 'APPROVED')
        rows = self.client.get('/api/v1/leave-mgmt/wfh/', **self.auth('director')).json()
        self.assertEqual(len(rows.get('results', rows)), 0)

    def test_director_leave_goes_to_admin_only(self):
        d = self.workdays(3, 1, from_day=2)[0]
        self.assertEqual(self.apply(d, role='director').status_code, 201)
        lv = LeaveRequest.objects.get(employee=self.emps['director'])
        self.assertEqual(lv.status, 'PENDING')
        from apps.notifications.models import Notification
        to = set(Notification.objects.filter(title__startswith='Leave request').values_list('recipient__role', flat=True))
        self.assertEqual(to, {'admin'})
        r = self.client.post(f'/api/v1/leave-mgmt/requests/{lv.id}/approve/', {}, content_type='application/json', **self.auth('admin'))
        self.assertEqual(r.status_code, 200, r.content)
        # staff leave can still be approved by the Director
        self.assertEqual(self.apply(d, role='intern').status_code, 201)
        st = LeaveRequest.objects.get(employee=self.emps['intern'])
        r = self.client.post(f'/api/v1/leave-mgmt/requests/{st.id}/approve/', {}, content_type='application/json', **self.auth('director'))
        self.assertEqual(r.status_code, 200, r.content)
