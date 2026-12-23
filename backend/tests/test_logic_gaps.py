"""Logic-gap fixes (owner: "fix all", 2 Dec 2026): holidays, class problems, batch changes,
missed check-out, locked-down roles/users endpoints."""
from datetime import date, datetime, time, timedelta
from unittest import mock

from django.test import TestCase, Client
from django.utils import timezone

from apps.accounts.models import User
from apps.attendance import no_checkin
from apps.attendance.models import AttendanceRecord, Holiday
from apps.employees.models import Department, Designation, Employee
from apps.leave.models import LeaveType, LeaveRequest
from apps.training.checks import class_problems
from apps.training.models import Course, Batch, ClassSchedule

PASSWORD = 'AgenticX@2026'
TODAY = timezone.localdate()


def next_weekday(d, wd):
    return d + timedelta(days=(wd - d.weekday()) % 7 or 7)


class LogicGapTest(TestCase):
    def setUp(self):
        self.client = Client()
        dept = Department.objects.create(name='Ops', code='DEPT-OPS')
        desig = Designation.objects.create(title='Staff', code='DES-STF', department=dept)
        self.cl = LeaveType.objects.create(name='Casual Leave', code='CL')
        self.emps = {}
        for i, key in enumerate(['director', 'admin', 'trainer', 'trainer2', 'intern'], start=1):
            role = 'trainer' if key == 'trainer2' else key
            user = User.objects.create_user(username=key, email=f'{key}@agenticx.co.in', password=PASSWORD, role=role)
            self.emps[key] = Employee.objects.create(employee_id=f'AKSKL0200{i}', user=user, full_name=key.title(),
                                                     email=user.email, date_of_joining=date(2024, 1, 1),
                                                     department=dept, designation=desig)
        self._tok = {}

    def auth(self, key):
        if key not in self._tok:
            r = self.client.post('/api/v1/auth/login/', {'email': f'{key}@agenticx.co.in', 'password': PASSWORD},
                                 content_type='application/json')
            self._tok[key] = {'HTTP_AUTHORIZATION': f"Token {r.json()['token']}"}
        return self._tok[key]

    # ---------- holidays ----------
    def test_holiday_is_not_a_working_day(self):
        mon = next_weekday(TODAY, 0)
        r = self.client.post('/api/v1/attendance-mgmt/holidays/', {'date': str(mon), 'name': 'Festival'},
                             content_type='application/json', **self.auth('director'))
        self.assertEqual(r.status_code, 201, r.content)
        # Interns can see but not add.
        self.assertEqual(self.client.get('/api/v1/attendance-mgmt/holidays/', **self.auth('intern')).status_code, 200)
        self.assertEqual(self.client.post('/api/v1/attendance-mgmt/holidays/', {'date': str(mon + timedelta(days=1)), 'name': 'x'},
                                          content_type='application/json', **self.auth('intern')).status_code, 403)
        # Leave Mon-Tue: first a message that Monday is a holiday (owner, 23 Dec 2026), then it counts only Tuesday.
        body = {'leave_type': self.cl.id, 'start_date': str(mon), 'end_date': str(mon + timedelta(days=1)),
                'reason': 'x', 'allow_lop': True}
        r = self.client.post('/api/v1/leave-mgmt/requests/', body, content_type='application/json', **self.auth('intern'))
        self.assertEqual(r.status_code, 400, r.content)
        self.assertEqual(r.json()['code'], 'holidays_in_range')
        self.assertIn('Festival', r.json()['detail'])
        self.assertEqual(r.json()['days'], [str(mon + timedelta(days=1))])
        # Only the holiday chosen: told no leave is needed.
        r = self.client.post('/api/v1/leave-mgmt/requests/', {**body, 'end_date': str(mon), 'holidays_ok': True},
                             content_type='application/json', **self.auth('intern'))
        self.assertEqual(r.json().get('code'), 'only_holidays', r.content)
        r = self.client.post('/api/v1/leave-mgmt/requests/', {**body, 'holidays_ok': True},
                             content_type='application/json', **self.auth('intern'))
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(float(r.json()['total_days']), 1)
        # The list shows only the leave day, not the holiday.
        self.assertEqual(r.json()['leave_dates'], [str(mon + timedelta(days=1))])
        lst = self.client.get('/api/v1/leave-mgmt/requests/', **self.auth('intern')).json()
        rows = lst['results'] if isinstance(lst, dict) else lst
        self.assertEqual(rows[0]['leave_dates'], [str(mon + timedelta(days=1))])
        # No Loss of Pay for not checking in on the holiday.
        with mock.patch.object(no_checkin, 'START_DATE', mon):
            no_checkin.mark_no_checkin(now=timezone.make_aware(datetime.combine(mon + timedelta(days=1), time(1, 0))), force=True)
        self.assertFalse(LeaveRequest.objects.filter(auto_marked=True, start_date=mon).exists())

    def test_holiday_message_gaps_23_dec(self):
        """23 Dec 2026 gap fixes: WFH gets the holiday message too; the holiday message comes after the
        other checks; people are told when a holiday changes their leave."""
        from apps.leave.models import WFHRequest
        from apps.notifications.models import Notification
        mon = next_weekday(TODAY, 0)
        tue = mon + timedelta(days=1)
        Holiday.objects.create(date=tue, name='Festival')
        url = '/api/v1/leave-mgmt/wfh/'
        body = {'start_date': str(mon), 'end_date': str(mon + timedelta(days=2)), 'reason': 'x'}
        r = self.client.post(url, body, content_type='application/json', **self.auth('intern'))
        self.assertEqual(r.json().get('code'), 'holidays_in_range', r.content)
        self.assertIn('Work from home is applied only', r.json()['detail'])
        r = self.client.post(url, {**body, 'start_date': str(tue), 'end_date': str(tue)},
                             content_type='application/json', **self.auth('intern'))
        self.assertEqual(r.json().get('code'), 'only_holidays')
        r = self.client.post(url, {**body, 'holidays_ok': True}, content_type='application/json', **self.auth('intern'))
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()['total_days'], 2)
        self.assertEqual(r.json()['leave_dates'], [str(mon), str(mon + timedelta(days=2))])
        # Leave on the same dates: the "work from home" clash is shown, not the holiday message.
        r = self.client.post('/api/v1/leave-mgmt/requests/', {'leave_type': self.cl.id, 'start_date': str(mon),
                             'end_date': str(mon + timedelta(days=2)), 'reason': 'x'},
                             content_type='application/json', **self.auth('intern'))
        self.assertEqual(r.json().get('code'), 'wfh_on_leave_days', r.content)
        WFHRequest.objects.all().delete()
        # A holiday added inside an approved leave / removed again: the person is told both times.
        thu = mon + timedelta(days=3)
        LeaveRequest.objects.create(employee=self.emps['trainer'], leave_type=self.cl, start_date=mon + timedelta(days=2),
                                    end_date=thu, total_days=2, reason='x', status='APPROVED')
        r = self.client.post('/api/v1/attendance-mgmt/holidays/', {'date': str(thu), 'name': 'Onam'},
                             content_type='application/json', **self.auth('admin'))
        self.assertEqual(r.status_code, 201, r.content)
        n = Notification.objects.filter(recipient=self.emps['trainer'].user, title='Your leave is shorter').first()
        self.assertIsNotNone(n)
        self.assertIn('Onam', n.message)
        h = Holiday.objects.get(date=thu)
        self.assertEqual(self.client.delete(f'/api/v1/attendance-mgmt/holidays/{h.id}/', **self.auth('admin')).status_code, 204)
        self.assertTrue(Notification.objects.filter(recipient=self.emps['trainer'].user,
                                                    title='A day was added back to your leave').exists())

    def test_holiday_break_alerts_and_wording_23_dec(self):
        """23 Dec 2026 gap fixes: a break added / removed together gives ONE alert per person; leave
        alerts name only the real days, not the holiday."""
        from apps.notifications.models import Notification
        mon = next_weekday(TODAY, 0)
        trainer = self.emps['trainer']
        lv = LeaveRequest.objects.create(employee=trainer, leave_type=self.cl, start_date=mon,
                                         end_date=mon + timedelta(days=4), total_days=5, reason='x', status='APPROVED')
        r = self.client.post('/api/v1/attendance-mgmt/holidays/', {'date': str(mon + timedelta(days=1)),
                             'end_date': str(mon + timedelta(days=3)), 'name': 'Break', 'kind': 'COMPANY'},
                             content_type='application/json', **self.auth('admin'))
        self.assertEqual(r.status_code, 201, r.content)
        alerts = Notification.objects.filter(recipient=trainer.user, title='Your leave is shorter')
        self.assertEqual(alerts.count(), 1)
        self.assertIn('are now holidays (Break)', alerts[0].message)
        self.assertIn('now 2 day(s)', alerts[0].message)
        ids = list(Holiday.objects.filter(name='Break').values_list('id', flat=True))
        self.assertEqual(self.client.post('/api/v1/attendance-mgmt/holidays/remove/', {'ids': ids},
                                          content_type='application/json', **self.auth('intern')).status_code, 403)
        r = self.client.post('/api/v1/attendance-mgmt/holidays/remove/', {'ids': ids},
                             content_type='application/json', **self.auth('admin'))
        self.assertEqual(r.json(), {'removed': 3})
        back = Notification.objects.filter(recipient=trainer.user, title='Days were added back to your leave')
        self.assertEqual(back.count(), 1)
        lv.refresh_from_db()
        self.assertEqual(float(lv.total_days), 5)
        # Approval alert names only the working days around a holiday.
        Holiday.objects.create(date=mon + timedelta(days=2), name='Festival')
        lv2 = LeaveRequest.objects.create(employee=self.emps['intern'], leave_type=self.cl, start_date=mon + timedelta(days=7),
                                          end_date=mon + timedelta(days=9), total_days=3, reason='x', status='PENDING')
        Holiday.objects.create(date=mon + timedelta(days=8), name='Festival 2')
        lv2.status = 'REJECTED'; lv2.review_remarks = 'No'; lv2.save()
        msg = Notification.objects.filter(recipient=self.emps['intern'].user, title='Leave not approved').first().message
        d1, d3 = mon + timedelta(days=7), mon + timedelta(days=9)
        self.assertIn(f'{d1:%d %b}, {d3:%d %b}', msg)

    def test_holiday_inside_wfh_changes_its_day_count(self):
        """21 Dec 2026 gap fix: a holiday added or removed inside a WFH request changes its number of days."""
        from apps.leave.models import WFHRequest
        mon = next_weekday(TODAY, 0)
        emp = self.emps['intern']
        w = WFHRequest.objects.create(employee=emp, start_date=mon, end_date=mon + timedelta(days=2), total_days=3,
                                      reason='x', status='APPROVED')
        one = WFHRequest.objects.create(employee=self.emps['trainer'], start_date=mon + timedelta(days=1),
                                        end_date=mon + timedelta(days=1), total_days=1, reason='x', status='PENDING')
        r = self.client.post('/api/v1/attendance-mgmt/holidays/', {'date': str(mon + timedelta(days=1)), 'name': 'Festival'},
                             content_type='application/json', **self.auth('admin'))
        self.assertEqual(r.status_code, 201, r.content)
        w.refresh_from_db(); one.refresh_from_db()
        self.assertEqual(w.total_days, 2)
        self.assertEqual(one.status, 'CANCELLED')
        h = Holiday.objects.get(date=mon + timedelta(days=1))
        self.assertEqual(self.client.delete(f'/api/v1/attendance-mgmt/holidays/{h.id}/', **self.auth('admin')).status_code, 204)
        w.refresh_from_db()
        self.assertEqual(w.total_days, 3)

    def test_holiday_added_later_removes_auto_lop(self):
        mon = next_weekday(TODAY, 0)
        with mock.patch.object(no_checkin, 'START_DATE', mon):
            no_checkin.mark_no_checkin(now=timezone.make_aware(datetime.combine(mon + timedelta(days=1), time(1, 0))), force=True)
        self.assertTrue(LeaveRequest.objects.filter(auto_marked=True, start_date=mon, status='APPROVED').exists())
        self.client.post('/api/v1/attendance-mgmt/holidays/', {'date': str(mon), 'name': 'Bandh'},
                         content_type='application/json', **self.auth('admin'))
        self.assertFalse(LeaveRequest.objects.filter(auto_marked=True, start_date=mon, status='APPROVED').exists())
        self.assertFalse(AttendanceRecord.objects.filter(date=mon, status='ABSENT').exists())

    # ---------- classes ----------
    def make_batch(self):
        course = Course.objects.create(course_code='C1', title='Python')
        b = Batch.objects.create(batch_id='B1', name='Batch 1', course=course,
                                 start_date=TODAY - timedelta(days=5), end_date=TODAY + timedelta(days=40))
        b.assigned_trainers.add(self.emps['trainer'], self.emps['trainer2'])
        return b

    def add_class(self, b, day, trainer='trainer'):
        return ClassSchedule.objects.create(batch=b, trainer=self.emps[trainer], topic='T', scheduled_date=day,
                                            start_time=time(10), end_time=time(12))

    def test_class_problems(self):
        b = self.make_batch()
        d1 = next_weekday(TODAY, 1)
        c1 = self.add_class(b, d1)
        c2 = self.add_class(b, d1 + timedelta(days=1), 'trainer2')
        c3 = self.add_class(b, d1 + timedelta(days=2))
        LeaveRequest.objects.create(employee=self.emps['trainer'], leave_type=self.cl, start_date=d1, end_date=d1,
                                    reason='x', status='APPROVED')
        self.emps['trainer2'].employment_status = 'INACTIVE'
        self.emps['trainer2'].save()
        Holiday.objects.create(date=d1 + timedelta(days=2), name='Onam')
        found = {c.id: r for c, r in class_problems()}
        self.assertIn('on leave', found[c1.id])
        self.assertIn('no longer active', found[c2.id])
        self.assertIn('Holiday', found[c3.id])
        r = self.client.get('/api/v1/training/classes/problems/', **self.auth('admin'))
        self.assertEqual(len(r.json()), 3)
        self.assertEqual(self.client.get('/api/v1/training/classes/problems/', **self.auth('trainer')).status_code, 403)

    def test_batch_change_tidies_classes(self):
        b = self.make_batch()
        late = self.add_class(b, b.end_date - timedelta(days=1))
        future = self.add_class(b, TODAY + timedelta(days=3), 'trainer2')
        url = f'/api/v1/training/batches/{b.id}/'
        body = {'end_date': str(b.end_date - timedelta(days=10)), 'assigned_trainers': [self.emps['trainer'].id]}
        r = self.client.patch(url, body, content_type='application/json', **self.auth('director'))
        self.assertEqual(r.status_code, 400)
        self.assertIn('batch_change_confirm', str(r.json()))
        r = self.client.patch(url, {**body, 'confirm_changes': True}, content_type='application/json', **self.auth('director'))
        self.assertEqual(r.status_code, 200, r.content)
        late.refresh_from_db()
        future.refresh_from_db()
        self.assertEqual(late.status, 'CANCELLED')
        self.assertEqual(future.trainer, self.emps['trainer'])

    # ---------- attendance ----------
    def test_missed_check_out_and_correction(self):
        day = TODAY - timedelta(days=1)
        rec = AttendanceRecord.objects.create(employee=self.emps['intern'], date=day, check_in_time=time(9, 20), status='PRESENT')
        with mock.patch.object(no_checkin, 'START_DATE', day - timedelta(days=3)):
            no_checkin.flag_missed_checkouts()
        rec.refresh_from_db()
        self.assertTrue(rec.missed_check_out)
        r = self.client.post(f'/api/v1/attendance-mgmt/records/{rec.id}/correction/',
                             {'check_out_time': '12:00', 'correction_notes': 'Forgot to check out'},
                             content_type='application/json', **self.auth('admin'))
        self.assertEqual(r.status_code, 200, r.content)
        rec.refresh_from_db()
        self.assertFalse(rec.missed_check_out)
        self.assertEqual(rec.status, 'HALF_DAY')        # 9:20 -> 12:00 is under 4 hours
        self.assertEqual(float(rec.total_hours), 2.67)

    # ---------- locked-down endpoints ----------
    def test_roles_and_users_locked(self):
        self.assertEqual(self.client.post('/api/v1/roles/', {'name': 'Hacker'}, content_type='application/json',
                                          **self.auth('intern')).status_code, 403)
        self.assertEqual(self.client.get('/api/v1/roles/', **self.auth('intern')).status_code, 403)
        users = self.client.get('/api/v1/users/', **self.auth('intern')).json()
        rows = users.get('results', users)
        self.assertEqual([u['email'] for u in rows], ['intern@agenticx.co.in'])
        self.assertEqual(self.client.post('/api/v1/roles/', {'name': 'X'}, content_type='application/json',
                                          **self.auth('admin')).status_code, 403)


class HolidayRangeAndLeaveTest(LogicGapTest):
    def test_range_and_leave_balance(self):
        from decimal import Decimal
        from apps.leave.models import LeaveBalance, CompOffCredit
        mon = next_weekday(TODAY, 0)
        intern = self.emps['intern']
        bal = LeaveBalance.objects.create(employee=intern, leave_type=self.cl, year=mon.year, allocated_days=12)
        # Approved CL Mon-Wed (3 days) in a month with enough CL.
        lv = LeaveRequest.objects.create(employee=intern, leave_type=self.cl, start_date=mon, end_date=mon + timedelta(days=2),
                                         total_days=3, reason='x', status='APPROVED')
        bal.used_days = Decimal('3'); bal.save()
        # Company leave Tue..next Mon (a range; the Sunday in between is skipped).
        r = self.client.post('/api/v1/attendance-mgmt/holidays/', {'date': str(mon + timedelta(days=1)), 'end_date': str(mon + timedelta(days=7)),
                             'name': 'Christmas break', 'kind': 'COMPANY'}, content_type='application/json', **self.auth('director'))
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()['added'], 6)
        lv.refresh_from_db(); bal.refresh_from_db()
        self.assertEqual(float(lv.total_days), 1)      # only Monday is still leave
        self.assertEqual(float(bal.used_days), 1)      # 2 days back to the balance
        # Removing one holiday day puts it back into the leave.
        h = Holiday.objects.get(date=mon + timedelta(days=1))
        self.assertEqual(self.client.delete(f'/api/v1/attendance-mgmt/holidays/{h.id}/', **self.auth('admin')).status_code, 204)
        lv.refresh_from_db(); bal.refresh_from_db()
        self.assertEqual(float(lv.total_days), 2)
        self.assertEqual(float(bal.used_days), 2)
        # Comp-off only for an off day.
        url = '/api/v1/leave-mgmt/comp-offs/'
        past_working = TODAY - timedelta(days=1)
        while past_working.weekday() == 6 or Holiday.objects.filter(date=past_working).exists():
            past_working -= timedelta(days=1)
        r = self.client.post(url, {'employee': intern.id, 'earned_on': str(past_working), 'reason': 'x'},
                             content_type='application/json', **self.auth('admin'))
        self.assertEqual(r.status_code, 400)
        sunday = TODAY - timedelta(days=(TODAY.weekday() + 1) % 7 or 7)
        r = self.client.post(url, {'employee': intern.id, 'earned_on': str(sunday), 'reason': 'Event'},
                             content_type='application/json', **self.auth('admin'))
        self.assertEqual(r.status_code, 400)   # did not check in that Sunday (3 Dec 2026 rule)
        AttendanceRecord.objects.create(employee=intern, date=sunday, check_in_time=time(10), status='PRESENT')
        r = self.client.post(url, {'employee': intern.id, 'earned_on': str(sunday), 'reason': 'Event'},
                             content_type='application/json', **self.auth('admin'))
        self.assertEqual(r.status_code, 201, r.content)

    def test_login_expires_when_unused(self):
        from rest_framework.authtoken.models import Token
        hdr = self.auth('intern')
        self.assertEqual(self.client.get('/api/v1/auth/me/', **hdr).status_code, 200)
        Token.objects.filter(user__email='intern@agenticx.co.in').update(created=timezone.now() - timedelta(days=8))
        self.assertEqual(self.client.get('/api/v1/auth/me/', **hdr).status_code, 401)
        self._tok.pop('intern')
        self.assertEqual(self.client.get('/api/v1/auth/me/', **self.auth('intern')).status_code, 200)  # log in again works


class PublicHolidayTest(LogicGapTest):
    def test_kerala_public_holidays_load(self):
        from apps.attendance.public_holidays import load_public_holidays
        added = load_public_holidays(2027, today=date(2026, 12, 3))
        self.assertEqual(len(added), 22)                      # 24 listed, 2 fall on a Sunday
        self.assertTrue(Holiday.objects.filter(date=date(2027, 9, 13), name='Thiruvonam').exists())
        self.assertFalse(Holiday.objects.filter(date=date(2027, 8, 15)).exists())   # Sunday
        self.assertEqual(load_public_holidays(2027, today=date(2026, 12, 3)), [])   # nothing twice
        r = self.client.get('/api/v1/attendance-mgmt/holidays/public/?year=2027', **self.auth('admin'))
        self.assertEqual(r.json()['missing'], 0)
        self.assertEqual(self.client.post('/api/v1/attendance-mgmt/holidays/public/', {'year': 2027},
                                          content_type='application/json', **self.auth('intern')).status_code, 403)
