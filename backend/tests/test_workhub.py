from django.test import TestCase, Client
from apps.accounts.models import User
from apps.employees.models import Department, Designation, Employee
from apps.training.models import Course, Batch, ClassSchedule
from apps.tasks.models import Task, TaskStatusHistory
from apps.daily_reports.models import DailyReport
from apps.attendance.models import AttendanceRecord
from apps.leave.models import LeaveType, LeaveRequest, LeaveBalance
from apps.meetings.models import Meeting, MeetingActionItem
from datetime import date, time, timedelta
from decimal import Decimal

class AgenticXWorkHubTestSuite(TestCase):
    def setUp(self):
        self.client = Client()

        # Departments & Designations
        self.dept = Department.objects.create(name='AI & Data Science', code='DEPT-AI')
        self.desig_lead = Designation.objects.create(title='Team Lead', code='DES-LEAD', department=self.dept)
        self.desig_trainer = Designation.objects.create(title='Trainer', code='DES-TRN', department=self.dept)
        self.desig_intern = Designation.objects.create(title='Intern', code='DES-INT', department=self.dept)

        # Users
        self.director_user = User.objects.create_user(username='director', email='director@agenticx.co.in', password='AgenticX@2026', role='director')
        self.trainer_user = User.objects.create_user(username='trainer', email='trainer@agenticx.co.in', password='AgenticX@2026', role='trainer')
        self.intern_user = User.objects.create_user(username='intern', email='intern@agenticx.co.in', password='AgenticX@2026', role='intern')

        # Employees
        self.director_emp = Employee.objects.create(
            employee_id='AGX-EMP-001',
            user=self.director_user,
            full_name='Test Director',
            email='director@agenticx.co.in',
            date_of_joining=date(2024, 1, 1),
            department=self.dept,
            designation=self.desig_lead,
        )

        self.trainer_emp = Employee.objects.create(
            employee_id='AGX-EMP-004',
            user=self.trainer_user,
            full_name='Dr. Ananya Nair',
            email='trainer@agenticx.co.in',
            date_of_joining=date(2024, 2, 1),
            department=self.dept,
            designation=self.desig_trainer,
        )

        self.intern_emp = Employee.objects.create(
            employee_id='AGX-EMP-007',
            user=self.intern_user,
            full_name='Arjun K',
            email='intern@agenticx.co.in',
            date_of_joining=date(2024, 9, 1),
            department=self.dept,
            designation=self.desig_intern,
        )

        # Authenticate director
        resp = self.client.post('/api/v1/auth/login/', {'email': 'director@agenticx.co.in', 'password': 'AgenticX@2026'}, content_type='application/json')
        self.token = resp.json()['token']
        self.headers = {'HTTP_AUTHORIZATION': f'Token {self.token}'}

    def test_01_authentication_flows(self):
        # Valid login
        resp = self.client.post('/api/v1/auth/login/', {'email': 'director@agenticx.co.in', 'password': 'AgenticX@2026'}, content_type='application/json')
        self.assertEqual(resp.status_code, 200)
        self.assertIn('token', resp.json())
        self.assertEqual(resp.json()['user']['role'], 'director')

        # Invalid password
        bad_resp = self.client.post('/api/v1/auth/login/', {'email': 'director@agenticx.co.in', 'password': 'WrongPassword'}, content_type='application/json')
        self.assertEqual(bad_resp.status_code, 401)

    def test_02_task_lifecycle_workflow(self):
        # Create Task
        task = Task.objects.create(
            task_code='TSK-TEST-1',
            title='Test Transformer Attention Map',
            description='Verify multi-head attention weights',
            priority='HIGH',
            status='ASSIGNED',
            due_date=date.today() + timedelta(days=2),
            created_by=self.director_emp
        )
        task.assignees.add(self.trainer_emp)

        # Steps 1-3 are done by the assignee (trainer); step 4 by the Director.
        trainer_token = self.client.post('/api/v1/auth/login/', {'email': 'trainer@agenticx.co.in', 'password': 'AgenticX@2026'}, content_type='application/json').json()['token']
        trainer_headers = {'HTTP_AUTHORIZATION': f'Token {trainer_token}'}

        # 1. Acknowledge
        r1 = self.client.post(f'/api/v1/work/tasks/{task.id}/acknowledge/', **trainer_headers)
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.json()['status'], 'ACKNOWLEDGED')

        # 2. Start
        r2 = self.client.post(f'/api/v1/work/tasks/{task.id}/start/', **trainer_headers)
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.json()['status'], 'IN_PROGRESS')

        # 3. Submit Review
        r3 = self.client.post(f'/api/v1/work/tasks/{task.id}/submit-review/', {'notes': 'Attention maps generated and saved in /models'}, content_type='application/json', **trainer_headers)
        self.assertEqual(r3.status_code, 200)
        self.assertEqual(r3.json()['status'], 'SUBMITTED_FOR_REVIEW')

        # 4. Approve
        r4 = self.client.post(f'/api/v1/work/tasks/{task.id}/approve/', {'feedback': 'Verified and approved by Director'}, content_type='application/json', **self.headers)
        self.assertEqual(r4.status_code, 200)
        self.assertEqual(r4.json()['status'], 'COMPLETED')

        # Verify audit history exists
        history_count = TaskStatusHistory.objects.filter(task=task).count()
        self.assertGreaterEqual(history_count, 4)

    def test_03_lms_and_conflict_detection(self):
        course = Course.objects.create(course_code='CRS-DS', title='Data Science AI', duration_weeks=16)
        batch = Batch.objects.create(batch_id='BCH-01', course=course, name='Batch A', start_date=date.today(), end_date=date.today() + timedelta(days=60))

        # Schedule class: 10:00 to 12:00
        ClassSchedule.objects.create(
            batch=batch,
            trainer=self.trainer_emp,
            topic='PyTorch Deep Learning',
            scheduled_date=date.today(),
            start_time=time(10, 0),
            end_time=time(12, 0),
            status='SCHEDULED'
        )

        # Test Conflict endpoint: 10:30 to 11:30 should CONFLICT
        resp_conflict = self.client.get(
            f'/api/v1/training/classes/check-conflict/?trainer_id={self.trainer_emp.id}&date={date.today()}&start_time=10:30&end_time=11:30',
            **self.headers
        )
        self.assertEqual(resp_conflict.status_code, 200)
        self.assertTrue(resp_conflict.json()['has_conflict'])
        self.assertEqual(resp_conflict.json()['conflicts_count'], 1)

        # Non-conflicting time: 14:00 to 16:00
        resp_no_conflict = self.client.get(
            f'/api/v1/training/classes/check-conflict/?trainer_id={self.trainer_emp.id}&date={date.today()}&start_time=14:00&end_time=16:00',
            **self.headers
        )
        self.assertEqual(resp_no_conflict.status_code, 200)
        self.assertFalse(resp_no_conflict.json()['has_conflict'])

    def test_04_attendance_and_late_calculation(self):
        # Check-in
        # Check-in is always for the logged-in person (here the director); employee_id is ignored.
        resp = self.client.post('/api/v1/attendance-mgmt/records/check-in/', {'employee_id': self.trainer_emp.id, 'is_wfh': False}, content_type='application/json', **self.headers)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['status'], 'PRESENT')
        self.assertEqual(resp.json()['employee'], self.director_emp.id)

        # Check-out
        resp_out = self.client.post('/api/v1/attendance-mgmt/records/check-out/', {'employee_id': self.trainer_emp.id}, content_type='application/json', **self.headers)
        self.assertEqual(resp_out.status_code, 200)

    def test_05_meeting_action_converted_to_task(self):
        mtg = Meeting.objects.create(
            title='Curriculum Review Sync',
            date_time=date.today() + timedelta(days=1),
            agenda='Review upcoming genai module',
            organizer=self.director_emp
        )

        action = MeetingActionItem.objects.create(
            meeting=mtg,
            description='Prepare 10 hands-on code labs for LangGraph',
            assignee=self.trainer_emp,
            due_date=date.today() + timedelta(days=5)
        )

        # Convert to task
        resp = self.client.post(f'/api/v1/collab/actions/{action.id}/convert-to-task/', **self.headers)
        self.assertEqual(resp.status_code, 200)
        self.assertIn('task_code', resp.json())

        # Verify task exists in tasks database
        created_task = Task.objects.get(id=resp.json()['task_id'])
        self.assertIn('LangGraph', created_task.description)
        self.assertEqual(created_task.status, 'ASSIGNED')

    def test_06_role_permission_scoping(self):
        # Authenticate as intern
        resp_intern = self.client.post('/api/v1/auth/login/', {'email': 'intern@agenticx.co.in', 'password': 'AgenticX@2026'}, content_type='application/json')
        intern_token = resp_intern.json()['token']
        intern_headers = {'HTTP_AUTHORIZATION': f'Token {intern_token}'}

        # Intern requests audit logs -> refused (audit log is Director/Admin only, since 26 Nov 2026)
        audit_resp = self.client.get('/api/v1/audit-mgmt/logs/', **intern_headers)
        self.assertEqual(audit_resp.status_code, 403)

