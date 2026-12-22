"""When someone stops being Active (owner "fix all gap", 22 Dec 2026)."""
from datetime import date, time, timedelta

from django.test import TestCase, Client
from django.utils import timezone

from apps.accounts.models import User
from apps.employees.models import Department, Designation, Employee
from apps.leave.models import LeaveType, LeaveRequest, WFHRequest
from apps.notifications.models import Notification
from apps.tasks.models import Task
from apps.training.models import Batch, ClassSchedule, Course

PASSWORD = 'AgenticX@2026'
TODAY = timezone.localdate()


class LeavingTest(TestCase):
    def setUp(self):
        self.client = Client()
        dept = Department.objects.create(name='Ops', code='DEPT-OPS')
        desig = Designation.objects.create(title='Staff', code='DES-STF', department=dept)
        self.cl = LeaveType.objects.create(name='Casual Leave', code='CL')
        self.emps = {}
        for i, key in enumerate(['director', 'admin', 'manager', 'trainer', 'trainer2', 'receptionist'], start=1):
            role = 'trainer' if key == 'trainer2' else key
            u = User.objects.create_user(username=key, email=f'{key}@agenticx.co.in', password=PASSWORD, role=role)
            self.emps[key] = Employee.objects.create(employee_id=f'AKSKL0200{i}', user=u, full_name=key.title(), email=u.email,
                                                     phone=f'98765000{i:02d}', date_of_joining=date(2024, 1, 1),
                                                     department=dept, designation=desig)
        self._tok = {}

    def auth(self, key):
        if key not in self._tok:
            r = self.client.post('/api/v1/auth/login/', {'email': f'{key}@agenticx.co.in', 'password': PASSWORD},
                                 content_type='application/json')
            self._tok[key] = {'HTTP_AUTHORIZATION': f"Token {r.json()['token']}"}
        return self._tok[key]

    def post(self, url, key, data=None):
        return self.client.post(url, data or {}, content_type='application/json', **self.auth(key))

    def leave(self, key):
        r = self.client.patch(f"/api/v1/org/employees/{self.emps[key].id}/",
                              {'employment_status': 'RESIGNED', 'last_working_day': str(TODAY)},
                              content_type='application/json', **self.auth('director'))
        self.assertEqual(r.status_code, 200, r.content)
        self.emps[key].refresh_from_db()

    def test_requests_cancelled_and_open_work_reported(self):
        emp = self.emps['receptionist']
        later = TODAY + timedelta(days=10)
        pending = LeaveRequest.objects.create(employee=emp, leave_type=self.cl, start_date=later, end_date=later,
                                              total_days=1, reason='x', status='PENDING')
        approved = LeaveRequest.objects.create(employee=emp, leave_type=self.cl, start_date=later + timedelta(days=1),
                                               end_date=later + timedelta(days=1), total_days=1, reason='x', status='APPROVED')
        wfh = WFHRequest.objects.create(employee=emp, start_date=later, end_date=later, total_days=1, reason='x', status='PENDING')
        task = Task.objects.create(task_code='TSK-0001', title='Follow up fees', description='x', due_date=later,
                                   created_by=self.emps['manager'], status='IN_PROGRESS')
        task.assignees.add(emp)
        Employee.objects.filter(pk=self.emps['trainer'].pk).update(reporting_manager=emp)
        self.leave('receptionist')
        pending.refresh_from_db(); approved.refresh_from_db(); wfh.refresh_from_db()
        self.assertEqual(pending.status, 'CANCELLED')
        self.assertEqual(wfh.status, 'CANCELLED')
        if approved.start_date.weekday() != 6:
            self.assertEqual(approved.status, 'REVOKED')
        d = Notification.objects.filter(recipient=self.emps['director'].user, title__icontains='no longer active').first()
        self.assertIsNotNone(d)
        self.assertIn('TSK-0001', d.message)
        self.assertIn('Trainer', d.message)
        self.assertTrue(Notification.objects.filter(recipient=self.emps['manager'].user, title__icontains='no longer active').exists())

    def test_people_who_left_cannot_get_new_things(self):
        emp = self.emps['receptionist']
        later = TODAY + timedelta(days=10)
        lv = LeaveRequest.objects.create(employee=emp, leave_type=self.cl, start_date=later, end_date=later,
                                         total_days=1, reason='x', status='PENDING')
        Employee.objects.filter(pk=emp.pk).update(employment_status='RESIGNED')   # left without the clean-up
        self.assertEqual(self.post(f'/api/v1/leave-mgmt/requests/{lv.id}/approve/', 'director').status_code, 400)
        sunday = TODAY - timedelta(days=(TODAY.weekday() + 1) % 7 or 7)
        r = self.post('/api/v1/leave-mgmt/comp-offs/', 'director', {'employee': emp.id, 'earned_on': str(sunday), 'reason': 'x'})
        self.assertEqual(r.status_code, 400)
        # trainers who left: not added to a batch, not given a class, not a substitute, not in Generate Classes
        course = Course.objects.create(course_code='C1', title='Python')
        b = Batch.objects.create(batch_id='B1', name='Batch 1', course=course,
                                 start_date=TODAY - timedelta(days=5), end_date=TODAY + timedelta(days=40))
        b.assigned_trainers.add(self.emps['trainer'], self.emps['trainer2'])
        Employee.objects.filter(pk=self.emps['trainer2'].pk).update(employment_status='RESIGNED')
        day = TODAY + timedelta(days=1 if TODAY.weekday() != 5 else 2)
        r = self.post('/api/v1/training/classes/', 'director', {'batch': b.id, 'trainer': self.emps['trainer2'].id, 'topic': 'T',
                      'scheduled_date': str(day), 'start_time': '10:00', 'end_time': '11:00'})
        self.assertEqual(r.status_code, 400)
        self.assertIn('no longer active', str(r.json()))
        c = ClassSchedule.objects.create(batch=b, trainer=self.emps['trainer'], topic='T', scheduled_date=day,
                                         start_time=time(10), end_time=time(11))
        r = self.post(f'/api/v1/training/classes/{c.id}/substitute/', 'director',
                      {'substitute_trainer_id': self.emps['trainer2'].id, 'substitution_reason': 'x'})
        self.assertEqual(r.status_code, 400)
        r = self.post(f'/api/v1/training/batches/{b.id}/generate-classes/', 'director',
                      {'days': [0, 1, 2], 'start_time': '14:00', 'end_time': '15:00', 'trainer_id': self.emps['trainer2'].id})
        self.assertEqual(r.status_code, 400)
        b2 = Batch.objects.create(batch_id='B2', name='Batch 2', course=course,
                                  start_date=TODAY, end_date=TODAY + timedelta(days=40))
        r = self.client.patch(f'/api/v1/training/batches/{b2.id}/', {'assigned_trainers': [self.emps['trainer2'].id]},
                              content_type='application/json', **self.auth('director'))
        self.assertEqual(r.status_code, 400)
        # a batch they were already on can still be edited
        r = self.client.patch(f'/api/v1/training/batches/{b.id}/', {'notes': 'ok',
                              'assigned_trainers': [self.emps['trainer'].id, self.emps['trainer2'].id]},
                              content_type='application/json', **self.auth('director'))
        self.assertEqual(r.status_code, 200, r.content)

    def test_second_round_gaps(self):
        """22 Dec 2026 second "fix all gap": waiting advance cancelled; the alert lists classes, batches with no
        other trainer, action points, tasks they gave and what was cancelled; "Reports to" only active people."""
        from apps.meetings.models import Meeting, MeetingActionItem
        from apps.payroll.models import SalaryAdvance
        emp = self.emps['trainer2']
        adv = SalaryAdvance.objects.create(employee=emp, amount=1000, reason='x')
        course = Course.objects.create(course_code='C9', title='Excel')
        b = Batch.objects.create(batch_id='B9', name='Batch 9', course=course, start_date=TODAY, end_date=TODAY + timedelta(days=30))
        b.assigned_trainers.add(emp)
        day = TODAY + timedelta(days=1 if TODAY.weekday() != 5 else 2)
        ClassSchedule.objects.create(batch=b, trainer=emp, topic='T', scheduled_date=day, start_time=time(10), end_time=time(11))
        m = Meeting.objects.create(title='Weekly', agenda='x', date_time=timezone.now() - timedelta(days=1), organizer=self.emps['director'])
        MeetingActionItem.objects.create(meeting=m, description='Send notes', assignee=emp, due_date=day)
        self.leave('trainer2')
        adv.refresh_from_db()
        self.assertEqual(adv.status, 'CANCELLED')
        msg = Notification.objects.filter(recipient=self.emps['director'].user, title__icontains='no longer active').first().message
        for bit in ('1 upcoming class', 'B9', 'meeting action point', 'salary advance'):
            self.assertIn(bit, msg)
        # "Reports to": someone who left can't be newly chosen
        r = self.client.patch(f"/api/v1/org/employees/{self.emps['receptionist'].id}/", {'reporting_manager': emp.id},
                              content_type='application/json', **self.auth('director'))
        self.assertEqual(r.status_code, 400)
        self.assertIn('no longer active', str(r.json()))
