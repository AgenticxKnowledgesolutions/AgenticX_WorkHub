"""Admin 'Data clean-up' for testing (owner, 9 Dec 2026)."""
from datetime import date, time
from unittest import mock

from django.test import TestCase, Client, override_settings

from apps.accounts.models import User
from apps.attendance.models import AttendanceRecord
from apps.employees.models import Employee
from apps.leave.models import LeaveType, LeaveBalance, LeaveRequest
from apps.tasks.models import Task
from apps.training.models import Course, Batch, ClassSchedule

PASSWORD = 'AgenticX@2026'


@override_settings(ALLOW_DATA_CLEANUP=True)
@mock.patch('apps.accounts.cleanup.backup_database', return_value='db_backup_test.sqlite3')
class CleanupTest(TestCase):
    def setUp(self):
        self.client = Client()
        self.emps = {}
        for i, role in enumerate(['admin', 'director', 'trainer'], start=1):
            u = User.objects.create_user(username=role, email=f'{role}@x.in', password=PASSWORD, role=role)
            self.emps[role] = Employee.objects.create(employee_id=f'AKSKL0200{i}', user=u, full_name=role.title(),
                                                      email=u.email, date_of_joining=date(2024, 1, 1))
        lt = LeaveType.objects.create(name='Casual Leave', code='CL', max_days_per_year=12)
        t = self.emps['trainer']
        LeaveBalance.objects.create(employee=t, leave_type=lt, year=2027, allocated_days=12, used_days=2)
        LeaveRequest.objects.create(employee=t, leave_type=lt, start_date=date(2027, 3, 1), end_date=date(2027, 3, 1),
                                    total_days=1, reason='x', status='APPROVED')
        AttendanceRecord.objects.create(employee=t, date=date(2027, 3, 2), check_in_time='09:30', status='PRESENT')
        self.course = Course.objects.create(course_code='AKS-X', title='X')
        b = Batch.objects.create(batch_id='AKS-X-01', name='X 01', course=self.course, start_date=date(2027, 1, 1), end_date=date(2027, 6, 1))
        b.assigned_trainers.add(t)
        ClassSchedule.objects.create(batch=b, trainer=t, topic='S1', scheduled_date=date(2027, 3, 3),
                                     start_time=time(10), end_time=time(11))
        Task.objects.create(title='T', created_by=self.emps['director'], due_date=date(2027, 3, 5))

    def h(self, role):
        r = self.client.post('/api/v1/auth/login/', {'email': f'{role}@x.in', 'password': PASSWORD}, content_type='application/json')
        return {'HTTP_AUTHORIZATION': f"Token {r.json()['token']}"}

    def test_admin_only_and_confirm_needed(self, _b):
        url = '/api/v1/admin-tools/cleanup/'
        self.assertEqual(self.client.get(url, **self.h('director')).status_code, 403)
        r = self.client.get(url, **self.h('admin'))
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()['enabled'])
        self.assertEqual(self.client.post(url, {'categories': ['tasks']}, content_type='application/json', **self.h('admin')).status_code, 400)
        r = self.client.post(url, {'categories': ['tasks'], 'confirm': 'DELETE'}, content_type='application/json', **self.h('admin'))
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(Task.objects.count(), 0)
        self.assertEqual(AttendanceRecord.objects.count(), 1)        # other kinds untouched

    def test_delete_one_person_with_classes(self, _b):
        url = '/api/v1/admin-tools/cleanup/person/'
        t = self.emps['trainer']
        r = self.client.post(url, {'employee': t.id, 'confirm': 'DELETE'}, content_type='application/json', **self.h('admin'))
        self.assertEqual(r.status_code, 200, r.content)
        self.assertFalse(Employee.objects.filter(pk=t.pk).exists())
        self.assertFalse(User.objects.filter(email='trainer@x.in').exists())
        self.assertEqual(LeaveRequest.objects.count() + AttendanceRecord.objects.count() + ClassSchedule.objects.count(), 0)
        self.assertEqual(Batch.objects.count(), 1)                    # the batch stays, without them
        own = self.client.post(url, {'employee': self.emps['admin'].id, 'confirm': 'DELETE'}, content_type='application/json', **self.h('admin'))
        self.assertEqual(own.status_code, 400)

    def test_clear_people_and_training_keeps_admin_and_courses(self, _b):
        r = self.client.post('/api/v1/admin-tools/cleanup/', {'categories': ['people', 'training', 'leave'], 'confirm': 'delete'},
                             content_type='application/json', **self.h('admin'))
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(list(User.objects.values_list('role', flat=True)), ['admin'])
        self.assertEqual(Batch.objects.count(), 0)
        self.assertEqual(Course.objects.count(), 1)

    @override_settings(ALLOW_DATA_CLEANUP=False)
    def test_switched_off_on_server(self, _b):
        r = self.client.post('/api/v1/admin-tools/cleanup/', {'categories': ['tasks'], 'confirm': 'DELETE'},
                             content_type='application/json', **self.h('admin'))
        self.assertEqual(r.status_code, 403)
        self.assertEqual(Task.objects.count(), 1)

    def test_clearing_attendance_pauses_lop_rule(self, _b):
        """17 Dec 2026: otherwise the timed job re-marks the kept staff as no-check-in Loss of Pay."""
        from apps.attendance.models import AppSetting
        AppSetting.objects.create(key='lop_start_date', value='2026-12-01')
        r = self.client.post('/api/v1/admin-tools/cleanup/', {'categories': ['attendance'], 'confirm': 'DELETE'},
                             content_type='application/json', **self.h('admin'))
        self.assertEqual(r.status_code, 200)
        self.assertIn('paused', r.json()['detail'])
        self.assertNotIn('lop_paused', r.json()['done'])
        self.assertFalse(AppSetting.objects.filter(key='lop_start_date').exists())

    def test_clearing_daily_reports_sets_start_day(self, _b):
        from apps.attendance.models import AppSetting
        from django.utils import timezone
        r = self.client.post('/api/v1/admin-tools/cleanup/', {'categories': ['daily_reports'], 'confirm': 'DELETE'},
                             content_type='application/json', **self.h('admin'))
        self.assertEqual(r.status_code, 200)
        self.assertIn('count from today', r.json()['detail'])
        self.assertEqual(AppSetting.objects.get(key='reports_start_date').value, timezone.localdate().isoformat())


class CleanupServerBackupTest(TestCase):
    """17 Dec 2026: on the server every clean-up saves its own backup (date + time), never today's nightly name."""

    def test_backup_names_do_not_overwrite(self):
        import tempfile
        from django.conf import settings
        from django.core.files.storage import FileSystemStorage
        from apps.accounts import cleanup
        tmp = tempfile.mkdtemp()
        with mock.patch.dict(settings.DATABASES['default'], {'ENGINE': 'django.db.backends.postgresql'}), \
                mock.patch('apps.accounts.server_jobs._storage', return_value=FileSystemStorage(location=tmp)), \
                mock.patch('apps.accounts.server_jobs.make_backup_bytes', return_value=b'x'):
            first = cleanup.backup_database()
            with mock.patch('django.utils.timezone.localtime') as lt:
                from datetime import datetime
                lt.return_value = datetime(2026, 12, 17, 15, 40, 5)
                second = cleanup.backup_database()
            from apps.accounts import server_jobs
            names = [b['name'] for b in server_jobs.list_backups()]
        self.assertRegex(first, r'backups/workhub_\d{4}-\d{2}-\d{2}_cleanup_\d{6}\.json\.gz\.enc$')
        self.assertTrue(second.endswith('workhub_2026-12-17_cleanup_154005.json.gz.enc'))
        self.assertEqual(len(names), 2)
