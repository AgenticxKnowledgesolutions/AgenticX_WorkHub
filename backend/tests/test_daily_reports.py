"""Daily work report rules (owner decision, 26 Nov 2026).

- Director sees all + missing list and reviews; Admin sees all + missing, view only.
- Others submit their own report for today, edit it the same day until reviewed, see only their own.
- Must submit: active non-Director/Admin employees, not on Sunday, not on approved leave.
"""
from datetime import date, datetime, timedelta
from unittest import mock

from django.test import TestCase, Client
from django.utils import timezone

from apps.accounts.models import User
from apps.daily_reports.models import DailyReport
from apps.employees.models import Department, Employee
from apps.leave.models import LeaveType, LeaveRequest

PASSWORD = 'AgenticX@2026'


class DailyReportRulesTest(TestCase):
    def setUp(self):
        self.client = Client()
        dept = Department.objects.create(name='Ops', code='DEPT-OPS')
        self.emps = {}
        for i, role in enumerate(['director', 'admin', 'manager', 'trainer', 'receptionist', 'intern'], start=1):
            u = User.objects.create_user(username=role, email=f'{role}@agenticx.co.in', password=PASSWORD, role=role)
            self.emps[role] = Employee.objects.create(employee_id=f'AKSKL0200{i}', user=u, full_name=role.title(),
                                                      email=u.email, date_of_joining=date(2024, 1, 1), department=dept)
        # added to WorkHub long ago, so past days count (18 Dec 2026 rule: missing only from the day added)
        Employee.objects.update(created_at=timezone.make_aware(datetime(2024, 1, 1, 9, 0)))
        self._tokens = {}

    def auth(self, role):
        if role not in self._tokens:
            r = self.client.post('/api/v1/auth/login/', {'email': f'{role}@agenticx.co.in', 'password': PASSWORD},
                                 content_type='application/json')
            self._tokens[role] = r.json()['token']
        return {'HTTP_AUTHORIZATION': f'Token {self._tokens[role]}'}

    def submit(self, role, **extra):
        data = {'completed_work': 'Finished module 3', 'employee': self.emps['director'].id, 'report_date': '2020-01-01', **extra}
        return self.client.post('/api/v1/daily-work/reports/', data, content_type='application/json', **self.auth(role))

    def rows(self, role):
        d = self.client.get('/api/v1/daily-work/reports/', **self.auth(role)).json()
        return d.get('results', d)

    def test_submit_is_always_own_and_today(self):
        r = self.submit('trainer')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()['employee'], self.emps['trainer'].id)       # not the posted employee
        self.assertEqual(r.json()['report_date'], timezone.localdate().isoformat())
        self.assertEqual(self.submit('trainer').status_code, 400)              # one per day
        self.assertEqual(self.submit('intern', completed_work='  ').status_code, 400)

    def test_visibility(self):
        self.submit('trainer'); self.submit('intern')
        self.assertEqual(len(self.rows('director')), 2)
        self.assertEqual(len(self.rows('admin')), 2)
        self.assertEqual([r['employee'] for r in self.rows('trainer')], [self.emps['trainer'].id])
        self.assertEqual(len(self.rows('receptionist')), 0)
        self.assertEqual(len(self.rows('manager')), 0)

    def test_missing_list_director_admin_only_and_rules(self):
        for role in ['manager', 'trainer', 'receptionist', 'intern']:
            self.assertEqual(self.client.get('/api/v1/daily-work/reports/missing/', **self.auth(role)).status_code, 403, role)
        monday = date(2026, 11, 23)
        self.submit  # noqa
        DailyReport.objects.create(employee=self.emps['trainer'], report_date=monday, completed_work='x')
        lt = LeaveType.objects.create(name='Casual Leave', code='CL')
        LeaveRequest.objects.create(employee=self.emps['intern'], leave_type=lt, start_date=monday, end_date=monday,
                                    reason='x', status='APPROVED')
        r = self.client.get(f'/api/v1/daily-work/reports/missing/?date={monday}', **self.auth('admin')).json()
        names = {e['full_name'] for e in r['missing_employees']}
        # Owner, 16 Dec 2026: staff only (not Director/Admin); not trainer (submitted), not intern (leave)
        self.assertEqual(names, {'Manager', 'Receptionist'})
        self.assertEqual(r['total_required'], 3)
        r = self.client.get(f'/api/v1/daily-work/reports/missing/?date={monday}', **self.auth('director')).json()
        self.assertEqual({e['full_name'] for e in r['missing_employees']}, {'Manager', 'Receptionist'})  # not themselves
        sunday = date(2026, 11, 22)
        r = self.client.get(f'/api/v1/daily-work/reports/missing/?date={sunday}', **self.auth('director')).json()
        self.assertEqual(r['missing_count'], 0)
        self.assertTrue(r['is_sunday'])

    def test_edit_rules(self):
        rid = self.submit('trainer').json()['id']
        url = f'/api/v1/daily-work/reports/{rid}/'
        self.assertEqual(self.client.patch(url, {'blockers': 'none'}, content_type='application/json', **self.auth('trainer')).status_code, 200)
        self.assertEqual(self.client.patch(url, {'blockers': 'x'}, content_type='application/json', **self.auth('director')).status_code, 403)
        # reviewed -> locked
        self.client.post(f'{url}review/', {'comment': 'Good'}, content_type='application/json', **self.auth('director'))
        self.assertEqual(self.client.patch(url, {'blockers': 'y'}, content_type='application/json', **self.auth('trainer')).status_code, 400)
        # older report -> locked
        old = DailyReport.objects.create(employee=self.emps['trainer'], report_date=timezone.localdate() - timedelta(days=1), completed_work='x')
        self.assertEqual(self.client.patch(f'/api/v1/daily-work/reports/{old.id}/', {'blockers': 'z'}, content_type='application/json', **self.auth('trainer')).status_code, 400)

    def test_delete_director_admin_only(self):
        # owner, 9 Dec 2026
        rid = self.submit('trainer').json()['id']
        url = f'/api/v1/daily-work/reports/{rid}/'
        self.assertEqual(self.client.delete(url, **self.auth('trainer')).status_code, 403)
        self.assertEqual(self.client.delete(url, **self.auth('director')).status_code, 204)
        self.assertFalse(DailyReport.objects.filter(id=rid).exists())
        rid = self.submit('manager').json()['id']
        self.assertEqual(self.client.delete(f'/api/v1/daily-work/reports/{rid}/', **self.auth('admin')).status_code, 204)
        # the Director can't delete their own report (the Admin reviews it); the Admin can
        rid = self.submit('director').json()['id']
        self.assertEqual(self.client.delete(f'/api/v1/daily-work/reports/{rid}/', **self.auth('director')).status_code, 403)
        self.assertEqual(self.client.delete(f'/api/v1/daily-work/reports/{rid}/', **self.auth('admin')).status_code, 204)

    def test_review_director_only(self):
        rid = self.submit('intern').json()['id']
        url = f'/api/v1/daily-work/reports/{rid}/review/'
        self.assertEqual(self.client.post(url, {'comment': 'x'}, content_type='application/json', **self.auth('admin')).status_code, 403)
        r = self.client.post(url, {'comment': 'Well done'}, content_type='application/json', **self.auth('director'))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['review_comment'], 'Well done')
        self.assertEqual(r.json()['reviewed_by_name'], 'Director')
        mine = self.rows('intern')[0]
        self.assertEqual(mine['review_comment'], 'Well done')      # the employee sees the feedback

    def test_director_reports_to_admin(self):
        # owner, 10 Dec 2026: the Director submits; only the Admin reviews it; the Admin can't review staff
        from apps.notifications.models import Notification
        rid = self.submit('director').json()['id']
        self.assertTrue(Notification.objects.filter(recipient=self.emps['admin'].user, title__startswith="Director's daily report").exists())
        url = f'/api/v1/daily-work/reports/{rid}/review/'
        self.assertEqual(self.post_json(url, 'director').status_code, 403)          # not own
        self.assertEqual(self.post_json(url, 'admin').status_code, 200)
        staff = self.submit('trainer').json()['id']
        self.assertEqual(self.post_json(f'/api/v1/daily-work/reports/{staff}/review/', 'admin').status_code, 403)
        mine = self.client.get('/api/v1/daily-work/reports/?mine=1', **self.auth('director')).json()
        self.assertEqual([x['employee_role'] for x in mine.get('results', mine)], ['director'])

    def post_json(self, url, role):
        return self.client.post(url, {'comment': 'ok'}, content_type='application/json', **self.auth(role))

    def test_today_endpoint(self):
        r = self.client.get('/api/v1/daily-work/reports/today/', **self.auth('admin')).json()
        self.assertFalse(r['required'])                              # the Admin doesn't have to submit
        self.submit('trainer')
        r = self.client.get('/api/v1/daily-work/reports/today/', **self.auth('trainer')).json()
        self.assertEqual(r['report']['completed_work'], 'Finished module 3')
        # Helper facts for the form (27 Nov 2026): attendance, tasks, classes and the month record.
        ctx = r['context']
        for key in ('attendance', 'tasks_completed_today', 'tasks_open', 'classes_today', 'month'):
            self.assertIn(key, ctx)
        self.assertLessEqual(ctx['month']['submitted_days'], ctx['month']['required_days'])

    def test_csv_scope(self):
        self.submit('trainer'); self.submit('intern', completed_work='Intern work')
        text = self.client.get('/api/v1/analytics/export/daily-reports/', **self.auth('trainer')).content.decode()
        self.assertIn('Finished module 3', text)
        self.assertNotIn('Intern work', text)


    def test_missing_only_from_the_day_added_to_workhub(self):
        """Owner, 18 Dec 2026: an old joining date must not make days before they were added count as missing
        (past reports can't be added)."""
        monday, next_monday = date(2026, 11, 23), date(2026, 11, 30)
        Employee.objects.filter(pk=self.emps['manager'].pk).update(created_at=timezone.make_aware(datetime(2026, 11, 25, 10, 0)))
        r = self.client.get(f'/api/v1/daily-work/reports/missing/?date={monday}', **self.auth('admin')).json()
        self.assertNotIn('Manager', {e['full_name'] for e in r['missing_employees']})
        r = self.client.get(f'/api/v1/daily-work/reports/missing/?date={next_monday}', **self.auth('admin')).json()
        self.assertIn('Manager', {e['full_name'] for e in r['missing_employees']})


    def test_reports_start_date_and_people_who_left(self):
        """18 Dec 2026 gap fixes: (1) clearing test reports sets a start day, earlier days never missing;
        (2) someone who left later still shows for the past days they missed."""
        from apps.attendance.models import AppSetting
        monday = date(2026, 11, 23)
        rec = self.emps['receptionist']
        Employee.objects.filter(pk=rec.pk).update(employment_status='RESIGNED', last_working_day=date(2026, 11, 27))
        User.objects.filter(pk=rec.user_id).update(is_active=False)
        names = lambda d: {e['full_name'] for e in self.client.get(f'/api/v1/daily-work/reports/missing/?date={d}', **self.auth('admin')).json()['missing_employees']}
        self.assertIn('Receptionist', names(monday))                 # still working then
        self.assertNotIn('Receptionist', names(date(2026, 11, 30)))  # after the last working day
        AppSetting.objects.create(key='reports_start_date', value='2026-11-25')
        self.assertEqual(names(monday), set())
        self.assertIn('Manager', names(date(2026, 11, 25)))
