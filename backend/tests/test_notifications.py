"""In-app notifications (27 Nov 2026): automatic messages on important events, live reminders,
and each person sees only their own."""
from datetime import date, time, timedelta
from decimal import Decimal

from django.test import TestCase, Client
from django.utils import timezone

from apps.accounts.models import User
from apps.employees.models import Department, Designation, Employee
from apps.leave.models import LeaveType, LeaveBalance
from apps.notifications.models import Notification
from apps.tasks.models import Task
from apps.training.models import Course, Batch, ClassSchedule

PASSWORD = 'AgenticX@2026'


class NotificationTest(TestCase):
    def setUp(self):
        self.client = Client()
        dept = Department.objects.create(name='Ops', code='DEPT-OPS')
        desig = Designation.objects.create(title='Staff', code='DES-STF', department=dept)
        self.cl = LeaveType.objects.create(name='Casual Leave', code='CL')
        self.emps = {}
        for i, role in enumerate(['director', 'admin', 'trainer', 'intern'], start=1):
            user = User.objects.create_user(username=role, email=f'{role}@agenticx.co.in', password=PASSWORD, role=role)
            emp = Employee.objects.create(employee_id=f'AKSKL0200{i}', user=user, full_name=role.title(), email=user.email,
                                          date_of_joining=date(2024, 1, 1), department=dept, designation=desig)
            LeaveBalance.objects.create(employee=emp, leave_type=self.cl, year=timezone.localdate().year + 1, allocated_days=Decimal('5'))
            self.emps[role] = emp
        self._tokens = {}

    def auth(self, role):
        if role not in self._tokens:
            r = self.client.post('/api/v1/auth/login/', {'email': f'{role}@agenticx.co.in', 'password': PASSWORD},
                                 content_type='application/json')
            self._tokens[role] = {'HTTP_AUTHORIZATION': f"Token {r.json()['token']}"}
        return self._tokens[role]

    def titles(self, role):
        return list(Notification.objects.filter(recipient=self.emps[role].user).values_list('title', flat=True))

    def test_task_assignment_and_review_flow(self):
        t = Task.objects.create(task_code='TSK-9001', title='Poster', description='x', due_date=timezone.localdate(),
                                created_by=self.emps['director'])
        t.assignees.add(self.emps['intern'])
        self.assertTrue(any('New task: TSK-9001' in x for x in self.titles('intern')))
        t.status = 'SUBMITTED_FOR_REVIEW'; t.save()
        self.assertTrue(any('submitted for review' in x for x in self.titles('director')))
        t.status = 'REWORK_REQUIRED'; t.save()
        self.assertTrue(any('Rework needed' in x for x in self.titles('intern')))

    def test_leave_request_goes_to_director_and_admin_and_result_to_employee(self):
        start = date(timezone.localdate().year + 1, 3, 10)
        while start.weekday() == 6:
            start += timedelta(days=1)
        r = self.client.post('/api/v1/leave-mgmt/requests/', {'leave_type': self.cl.id, 'start_date': str(start),
                             'end_date': str(start), 'reason': 'Family'}, content_type='application/json', **self.auth('intern'))
        self.assertIn(r.status_code, (200, 201), r.content)
        self.assertTrue(any('Leave request: Intern' in x for x in self.titles('director')))
        self.assertTrue(any('Leave request: Intern' in x for x in self.titles('admin')))
        self.assertFalse(self.titles('intern'))  # never told about their own action
        self.client.post(f"/api/v1/leave-mgmt/requests/{r.json()['id']}/approve/", {}, content_type='application/json', **self.auth('director'))
        self.assertIn('Leave approved', self.titles('intern'))

    def test_class_substitute_and_cancel(self):
        course = Course.objects.create(course_code='AKS-T', title='Testing', duration_weeks=4)
        batch = Batch.objects.create(batch_id='B-1', course=course, name='Batch A', start_date=timezone.localdate(),
                                     end_date=timezone.localdate() + timedelta(days=30))
        batch.assigned_trainers.add(self.emps['trainer'])
        self.assertTrue(any('Batch assigned to you' in x for x in self.titles('trainer')))
        c = ClassSchedule.objects.create(batch=batch, trainer=self.emps['trainer'], topic='Intro',
                                         scheduled_date=timezone.localdate() + timedelta(days=2), start_time=time(10), end_time=time(12))
        self.assertTrue(any('New class scheduled' in x for x in self.titles('trainer')))
        c.substitute_trainer = self.emps['intern']; c.save()
        self.assertTrue(any('Please take a class' in x for x in self.titles('intern')))
        c.status = 'CANCELLED'; c.save()
        self.assertTrue(any('Class cancelled' in x for x in self.titles('trainer')))

    def test_summary_is_private_and_mark_read(self):
        Notification.objects.create(recipient=self.emps['intern'].user, category='TASK', title='Only for intern')
        mine = self.client.get('/api/v1/alerts/notifications/summary/', **self.auth('intern')).json()
        self.assertEqual(mine['unread'], 1)
        self.assertIn('alerts', mine)
        other = self.client.get('/api/v1/alerts/notifications/summary/', **self.auth('trainer')).json()
        self.assertEqual(other['unread'], 0)
        nid = mine['items'][0]['id']
        # Someone else can't mark it read; the owner can.
        self.client.post(f'/api/v1/alerts/notifications/{nid}/read/', **self.auth('trainer'))
        self.assertFalse(Notification.objects.get(pk=nid).is_read)
        self.client.post('/api/v1/alerts/notifications/read-all/', **self.auth('intern'))
        self.assertTrue(Notification.objects.get(pk=nid).is_read)

    def test_live_reminders(self):
        t = Task.objects.create(task_code='TSK-9002', title='Old', description='x',
                                due_date=timezone.localdate() - timedelta(days=3), created_by=self.emps['director'])
        t.assignees.add(self.emps['intern'])
        keys = [a['key'] for a in self.client.get('/api/v1/alerts/notifications/summary/', **self.auth('intern')).json()['alerts']]
        self.assertIn('tasks-overdue', keys)
        t.status = 'SUBMITTED_FOR_REVIEW'; t.save()
        keys = [a['key'] for a in self.client.get('/api/v1/alerts/notifications/summary/', **self.auth('director')).json()['alerts']]
        self.assertIn('tasks-review', keys)

    def test_meeting_reminder_ten_minutes_before_once(self):
        from datetime import timedelta as td
        from apps.meetings.models import Meeting
        soon = Meeting.objects.create(title='Weekly sync', date_time=timezone.now() + td(minutes=8), agenda='x',
                                      organizer=self.emps['director'])
        soon.participants.add(self.emps['trainer'])
        later = Meeting.objects.create(title='Later', date_time=timezone.now() + td(hours=3), agenda='x',
                                       organizer=self.emps['director'])
        later.participants.add(self.emps['trainer'])
        Notification.objects.all().delete()
        # Any bell refresh sends the due reminder, once.
        self.client.get('/api/v1/alerts/notifications/summary/', **self.auth('intern'))
        self.client.get('/api/v1/alerts/notifications/summary/', **self.auth('intern'))
        self.assertEqual([t for t in self.titles('trainer') if t.startswith('Meeting in')], [self.titles('trainer')[0]])
        self.assertIn('Weekly sync', self.titles('trainer')[0])
        self.assertTrue(any('Weekly sync' in t for t in self.titles('director')))   # organiser too
        self.assertFalse(any('Later' in t for t in self.titles('trainer')))
        # Moving the meeting sends a fresh reminder when it is near again.
        soon.date_time = timezone.now() + td(minutes=5); soon.save()
        soon.refresh_from_db()
        self.assertIsNone(soon.reminder_sent_at)
