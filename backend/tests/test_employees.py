"""Employee management rules (owner decision, 21 Nov 2026).

- Director adds/edits employees; Admin views all details (read only); others see a basic directory.
- Adding creates the login (no password) and emails a set-password link; editing emails a notice.
- The employee sets a password via the link, then can change it after logging in.
- Inactive/Resigned blocks login immediately. Delete for good: Director/Admin (17 Dec 2026).
"""
import re
from datetime import date

from django.core import mail
from django.test import TestCase, Client, override_settings

from apps.accounts.models import User
from apps.employees.models import Department, Designation, Employee
from apps.leave.models import LeaveType, LeaveBalance

PASSWORD = 'AgenticX@2026'


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend', SITE_URL='http://testserver')
class EmployeeRulesTest(TestCase):
    def setUp(self):
        self.client = Client()
        self.dept = Department.objects.create(name='Training', code='DEPT-TRN')
        self.desig = Designation.objects.create(title='Trainer', code='DES-TRN', department=self.dept)
        LeaveType.objects.create(name='Casual Leave', code='CL', max_days_per_year=12)
        self.emps = {}
        for i, role in enumerate(['director', 'admin', 'trainer', 'intern'], start=1):
            u = User.objects.create_user(username=role, email=f'{role}@agenticx.co.in', password=PASSWORD, role=role)
            self.emps[role] = Employee.objects.create(employee_id=f'AKSKL0200{i}', user=u, full_name=role.title() + ' Person',
                                                      email=u.email, phone='9876543210', date_of_joining=date(2024, 1, 1),
                                                      department=self.dept, designation=self.desig)
        self._tokens = {}

    def auth(self, role):
        if role not in self._tokens:
            r = self.client.post('/api/v1/auth/login/', {'email': f'{role}@agenticx.co.in', 'password': PASSWORD},
                                 content_type='application/json')
            self._tokens[role] = r.json()['token']
        return {'HTTP_AUTHORIZATION': f'Token {self._tokens[role]}'}

    def new_emp(self, as_role='director', **extra):
        data = {'full_name': 'Test Person', 'email': 'New.Person@Example.com', 'phone': '9496000000', 'date_of_joining': '2026-11-21',
                'department': self.dept.id, 'designation': self.desig.id, 'role': 'receptionist',
                'emergency_contact_name': 'Rahul (Brother)', 'emergency_contact_phone': '9847012345', **extra}
        return self.client.post('/api/v1/org/employees/', data, content_type='application/json', **self.auth(as_role))

    def test_only_director_or_admin_can_add(self):
        for role in ['trainer', 'intern']:
            self.assertEqual(self.new_emp(role).status_code, 403, role)
        r = self.new_emp()
        self.assertEqual(r.status_code, 201, r.content)
        body = r.json()
        self.assertEqual(body['employee_id'], 'AKSKL02005')            # next running number
        self.assertEqual(body['email'], 'new.person@example.com')            # stored lower-case
        u = User.objects.get(email='new.person@example.com')
        self.assertEqual(u.role, 'receptionist')
        self.assertFalse(u.has_usable_password())                      # set via the email link
        self.assertTrue(LeaveBalance.objects.filter(employee__user=u).exists())

    def test_welcome_email_and_set_password_then_login_and_change(self):
        self.new_emp()
        self.assertEqual(len(mail.outbox), 1)
        msg = mail.outbox[0]
        self.assertEqual(msg.to, ['new.person@example.com'])
        self.assertNotIn(PASSWORD, msg.body)
        # cannot log in before setting a password
        r = self.client.post('/api/v1/auth/login/', {'email': 'new.person@example.com', 'password': 'x'}, content_type='application/json')
        self.assertEqual(r.status_code, 401)
        uid, token = re.search(r'uid=([^&\s]+)&token=(\S+)', msg.body).groups()
        bad = self.client.post('/api/v1/auth/set-password/', {'uid': uid, 'token': token, 'password': '123'}, content_type='application/json')
        self.assertEqual(bad.status_code, 400)                          # too weak
        ok = self.client.post('/api/v1/auth/set-password/', {'uid': uid, 'token': token, 'password': 'Kollam#Office7'}, content_type='application/json')
        self.assertEqual(ok.status_code, 200, ok.content)
        again = self.client.post('/api/v1/auth/set-password/', {'uid': uid, 'token': token, 'password': 'Another#Pass9'}, content_type='application/json')
        self.assertEqual(again.status_code, 400)                        # link works only once
        r = self.client.post('/api/v1/auth/login/', {'email': 'new.person@example.com', 'password': 'Kollam#Office7'}, content_type='application/json')
        self.assertEqual(r.status_code, 200)
        h = {'HTTP_AUTHORIZATION': f"Token {r.json()['token']}"}
        wrong = self.client.post('/api/v1/auth/change-password/', {'current_password': 'nope', 'new_password': 'New#Pass2026'}, content_type='application/json', **h)
        self.assertEqual(wrong.status_code, 400)
        ch = self.client.post('/api/v1/auth/change-password/', {'current_password': 'Kollam#Office7', 'new_password': 'New#Pass2026'}, content_type='application/json', **h)
        self.assertEqual(ch.status_code, 200)
        r = self.client.post('/api/v1/auth/login/', {'email': 'new.person@example.com', 'password': 'New#Pass2026'}, content_type='application/json')
        self.assertEqual(r.status_code, 200)

    def test_edit_rules_and_emails(self):
        emp_id = self.new_emp().json()['id']
        mail.outbox.clear()
        url = f'/api/v1/org/employees/{emp_id}/'
        self.assertEqual(self.client.patch(url, {'phone': '9496111111'}, content_type='application/json', **self.auth('intern')).status_code, 403)
        r = self.client.patch(url, {'phone': '9496111111', 'role': 'trainer'}, content_type='application/json', **self.auth('director'))
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(User.objects.get(email='new.person@example.com').role, 'trainer')
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('Phone', mail.outbox[0].body)
        mail.outbox.clear()
        r = self.client.patch(url, {'email': 'person.new@example.com'}, content_type='application/json', **self.auth('director'))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(mail.outbox[0].to, ['person.new@example.com'])  # new set-password link
        self.assertTrue(User.objects.filter(email='person.new@example.com').exists())

    def test_blood_group_add_edit_and_privacy(self):
        r = self.new_emp(blood_group='O+')
        self.assertEqual(r.json()['blood_group'], 'O+')
        url = f"/api/v1/org/employees/{r.json()['id']}/"
        self.assertEqual(self.client.patch(url, {'blood_group': 'AB-'}, content_type='application/json', **self.auth('director')).json()['blood_group'], 'AB-')
        self.assertEqual(self.client.patch(url, {'blood_group': 'Z+'}, content_type='application/json', **self.auth('director')).status_code, 400)
        # Not shown in the basic directory that other staff see.
        self.assertNotIn('blood_group', self.client.get(url, **self.auth('intern')).json())

    def test_emergency_contact_is_mandatory(self):
        r = self.new_emp(emergency_contact_name='', emergency_contact_phone='')
        self.assertEqual(r.status_code, 400)
        self.assertIn('emergency_contact_name', r.json())
        self.assertIn('emergency_contact_phone', r.json())
        self.assertEqual(self.new_emp(emergency_contact_phone='abc').status_code, 400)
        emp = self.new_emp().json()
        url = f"/api/v1/org/employees/{emp['id']}/"
        # Saving the full form without them is refused; small updates (e.g. status) still work.
        bad = self.client.patch(url, {'full_name': 'Test Person', 'emergency_contact_phone': ''}, content_type='application/json', **self.auth('director'))
        self.assertEqual(bad.status_code, 400)
        Employee.objects.filter(pk=emp['id']).update(emergency_contact_name='', emergency_contact_phone='')
        ok = self.client.patch(url, {'phone': '9496222222'}, content_type='application/json', **self.auth('director'))
        self.assertNotEqual(ok.status_code, 400, ok.content)

    def test_emergency_contact_cannot_be_the_employee(self):
        # Own name (with a relation in brackets, other case) and own number (+91, spaces) are refused.
        r = self.new_emp(emergency_contact_name='test  person (self)', emergency_contact_phone='+91 94960 00000')
        self.assertEqual(r.status_code, 400)
        self.assertIn('emergency_contact_name', r.json())
        self.assertIn('emergency_contact_phone', r.json())
        self.assertEqual(self.new_emp(emergency_contact_phone='9496000000').status_code, 400)
        emp = self.new_emp().json()
        url = f"/api/v1/org/employees/{emp['id']}/"
        # Changing the employee's own phone to the emergency number is refused too.
        bad = self.client.patch(url, {'phone': '9847012345'}, content_type='application/json', **self.auth('director'))
        self.assertEqual(bad.status_code, 400)
        self.assertIn('emergency_contact_phone', bad.json())
        good = self.client.patch(url, {'emergency_contact_name': 'Anil (Father)', 'emergency_contact_phone': '9847099999'},
                                 content_type='application/json', **self.auth('director'))
        self.assertEqual(good.status_code, 200, good.content)

    def test_experience_certificate_upload_private(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import override_settings
        import tempfile
        emp = self.new_emp().json()
        with tempfile.TemporaryDirectory() as tmp, override_settings(PRIVATE_FILES_ROOT=tmp):
            f = SimpleUploadedFile('exp.pdf', b'%PDF-1.4 test file', content_type='application/pdf')
            r = self.client.post('/api/v1/docs/files/', {'kind': 'EMPLOYEE', 'owner_employee': emp['id'], 'doc_type': 'EXPERIENCE',
                                                         'title': 'Experience - exp', 'upload': f}, **self.auth('director'))
            self.assertEqual(r.status_code, 201, r.content)
            self.assertEqual(r.json()['doc_type'], 'EXPERIENCE')
            listed = self.client.get(f"/api/v1/docs/files/?kind=EMPLOYEE&owner={emp['id']}", **self.auth('trainer')).json()
            self.assertEqual(len(listed.get('results', listed)), 0)   # other staff can't see it

    def test_duplicate_email_and_bad_phone(self):
        self.assertEqual(self.new_emp(email='trainer@agenticx.co.in').status_code, 400)
        self.assertEqual(self.new_emp(phone='abc').status_code, 400)
        self.assertEqual(self.new_emp(employee_id='AKSKL02001').status_code, 400)

    def test_deactivate_blocks_login_and_no_delete(self):
        h = self.auth('trainer')
        url = f"/api/v1/org/employees/{self.emps['trainer'].id}/"
        self.assertEqual(self.client.delete(url, **self.auth('director')).status_code, 400)   # delete needs ?confirm=<Employee ID>
        r = self.client.patch(url, {'employment_status': 'RESIGNED'}, content_type='application/json', **self.auth('director'))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.client.get('/api/v1/org/employees/', **h).status_code, 401)   # old session ended
        r = self.client.post('/api/v1/auth/login/', {'email': 'trainer@agenticx.co.in', 'password': PASSWORD}, content_type='application/json')
        self.assertEqual(r.status_code, 403)

    def test_director_cannot_lock_themselves_out(self):
        url = f"/api/v1/org/employees/{self.emps['director'].id}/"
        h = self.auth('director')
        self.assertEqual(self.client.patch(url, {'role': 'admin'}, content_type='application/json', **h).status_code, 403)
        self.assertEqual(self.client.patch(url, {'employment_status': 'INACTIVE'}, content_type='application/json', **h).status_code, 403)

    def test_who_sees_what(self):
        def row(role, who):
            data = self.client.get('/api/v1/org/employees/', **self.auth(role)).json()
            rows = data.get('results', data)
            return next(e for e in rows if e['email'] == f'{who}@agenticx.co.in')
        for role in ['director', 'admin']:
            self.assertIn('phone', row(role, 'trainer'), role)
        self.assertNotIn('phone', row('intern', 'trainer'))   # basic directory only
        self.assertIn('phone', row('intern', 'intern'))       # own record in full

    def test_resend_invite_director_only(self):
        url = f"/api/v1/org/employees/{self.emps['trainer'].id}/send-invite/"
        self.assertEqual(self.client.post(url, **self.auth('intern')).status_code, 403)
        self.assertEqual(self.client.post(url, **self.auth('director')).status_code, 200)
        self.assertEqual(mail.outbox[-1].to, ['trainer@agenticx.co.in'])

    def test_login_link_without_email(self):
        url = f"/api/v1/org/employees/{self.emps['trainer'].id}/login-link/"
        self.assertEqual(self.client.post(url, **self.auth('intern')).status_code, 403)
        r = self.client.post(url, **self.auth('director'))
        self.assertEqual(r.status_code, 200, r.content)
        self.assertIn('/set-password?uid=', r.json()['link'])
        own = f"/api/v1/org/employees/{self.emps['director'].id}/login-link/"
        self.assertEqual(self.client.post(own, **self.auth('director')).status_code, 400)

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.smtp.EmailBackend')
    def test_login_link_disabled_once_email_is_set_up(self):
        url = f"/api/v1/org/employees/{self.emps['trainer'].id}/login-link/"
        self.assertEqual(self.client.post(url, **self.auth('director')).status_code, 400)

    def test_employee_id_prefix_added_automatically(self):
        r = self.new_emp(employee_id='2010')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()['employee_id'], 'AKSKL02010')
        r = self.new_emp(email='x2@example.com', employee_id='AKSKL123')
        self.assertEqual(r.status_code, 400)
        r = self.new_emp(email='x3@example.com', employee_id='')
        self.assertEqual(r.json()['employee_id'], 'AKSKL02011')   # continues after the highest number

    def test_director_adds_custom_designation_and_department(self):
        r = self.client.post('/api/v1/org/designations/', {'title': 'Python Trainer'}, content_type='application/json', **self.auth('director'))
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(r.json()['code'].startswith('DES-PYTHON'))
        dup = self.client.post('/api/v1/org/designations/', {'title': 'python trainer'}, content_type='application/json', **self.auth('director'))
        self.assertEqual(dup.status_code, 400)
        # 9 Dec 2026: the Admin adds the Director, so the Admin may add designations/departments too.
        self.assertEqual(self.client.post('/api/v1/org/designations/', {'title': 'X'}, content_type='application/json', **self.auth('admin')).status_code, 201)
        self.assertEqual(self.client.post('/api/v1/org/designations/', {'title': 'Y'}, content_type='application/json', **self.auth('trainer')).status_code, 403)
        d = self.client.post('/api/v1/org/departments/', {'name': 'Front Office'}, content_type='application/json', **self.auth('director'))
        self.assertEqual(d.status_code, 201, d.content)
        emp = self.new_emp(designation=r.json()['id'], department=d.json()['id'])
        self.assertEqual(emp.status_code, 201, emp.content)
        self.assertEqual(emp.json()['designation_title'], 'Python Trainer')

    def test_admin_adds_director_director_adds_others(self):
        """Owner, 9 Dec 2026: the Admin adds the Director (who gets the login email); the Director adds
        everyone else and can't touch the Admin's account."""
        # Admin: every role except Admin (owner, 17 Dec 2026: only one Admin)
        self.assertEqual(self.new_emp('admin').status_code, 201)                       # receptionist
        self.assertEqual(self.new_emp('admin', role='admin', email='a3@example.com').status_code, 403)
        trainer = f"/api/v1/org/employees/{self.emps['trainer'].id}/"
        self.assertEqual(self.client.patch(trainer, {'role': 'admin'}, content_type='application/json', **self.auth('admin')).status_code, 403)
        r = self.new_emp('admin', role='director', email='newdir@example.com')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(User.objects.get(email='newdir@example.com').role, 'director')
        self.assertEqual(mail.outbox[-1].to, ['newdir@example.com'])
        new_id = r.json()['id']
        url = f'/api/v1/org/employees/{new_id}/'
        self.assertEqual(self.client.patch(url, {'phone': '9496222222'}, content_type='application/json', **self.auth('admin')).status_code, 200)
        self.assertEqual(self.client.patch(url, {'role': 'manager'}, content_type='application/json', **self.auth('admin')).status_code, 200)
        self.assertEqual(self.client.patch(url, {'role': 'director'}, content_type='application/json', **self.auth('admin')).status_code, 200)
        self.assertEqual(self.client.post(f'{url}login-link/', **self.auth('admin')).status_code, 200)
        self.assertEqual(self.client.post(f'{url}send-invite/', **self.auth('admin')).status_code, 200)
        # Director: everyone except Admins
        self.assertEqual(self.new_emp('director', role='admin', email='a2@example.com').status_code, 403)
        self.assertEqual(self.new_emp('director', email='rec@example.com').status_code, 201)
        admin_url = f"/api/v1/org/employees/{self.emps['admin'].id}/"
        self.assertEqual(self.client.patch(admin_url, {'phone': '9496333333'}, content_type='application/json', **self.auth('director')).status_code, 403)
        self.assertEqual(self.client.patch(admin_url, {'employment_status': 'INACTIVE'}, content_type='application/json', **self.auth('director')).status_code, 403)
        self.assertEqual(self.client.post(f'{admin_url}login-link/', **self.auth('director')).status_code, 403)
        self.assertEqual(self.client.post(f'{admin_url}send-invite/', **self.auth('director')).status_code, 403)
        trainer_url = f"/api/v1/org/employees/{self.emps['trainer'].id}/"
        self.assertEqual(self.client.patch(trainer_url, {'role': 'admin'}, content_type='application/json', **self.auth('director')).status_code, 403)
        # The Admin edits their own details (nobody else can), but not their own role.
        own = f"/api/v1/org/employees/{self.emps['admin'].id}/"
        self.assertEqual(self.client.patch(own, {'phone': '9496444444'}, content_type='application/json', **self.auth('admin')).status_code, 200)
        self.assertEqual(self.client.patch(own, {'role': 'director'}, content_type='application/json', **self.auth('admin')).status_code, 403)

    def test_director_does_not_see_admins_private_details(self):
        data = self.client.get('/api/v1/org/employees/', **self.auth('director')).json()
        rows = data.get('results', data)
        admin_row = next(e for e in rows if e['email'] == 'admin@agenticx.co.in')
        self.assertNotIn('phone', admin_row)
        data = self.client.get('/api/v1/org/employees/', **self.auth('admin')).json()
        rows = data.get('results', data)
        self.assertIn('phone', next(e for e in rows if e['email'] == 'director@agenticx.co.in'))

    def test_intern_role_no_longer_offered(self):
        """Owner, 9 Dec 2026: new employees can't be Interns; an existing Intern keeps the role until changed."""
        self.assertEqual(self.new_emp(role='intern', email='i2@example.com').status_code, 400)
        trainer_url = f"/api/v1/org/employees/{self.emps['trainer'].id}/"
        self.assertEqual(self.client.patch(trainer_url, {'role': 'intern'}, content_type='application/json', **self.auth('director')).status_code, 400)
        intern_url = f"/api/v1/org/employees/{self.emps['intern'].id}/"
        self.assertEqual(self.client.patch(intern_url, {'role': 'intern', 'phone': '9496555555'}, content_type='application/json', **self.auth('director')).status_code, 200)
        self.assertEqual(self.client.patch(intern_url, {'role': 'trainer'}, content_type='application/json', **self.auth('director')).status_code, 200)

    def test_delete_employee(self):
        """Owner, 17 Dec 2026: Director/Admin delete a person for good (typing their Employee ID);
        never yourself, never the Admin, never the only active Director."""
        from apps.attendance.models import AttendanceRecord
        trainer = self.emps['trainer']
        AttendanceRecord.objects.create(employee=trainer, date=date(2026, 12, 1), status='PRESENT')
        url = f'/api/v1/org/employees/{trainer.id}/'
        self.assertEqual(self.client.delete(f'{url}?confirm={trainer.employee_id}', **self.auth('intern')).status_code, 403)
        self.assertEqual(self.client.delete(f'{url}?confirm=WRONG', **self.auth('director')).status_code, 400)
        self.assertEqual(self.client.delete(f'{url}?confirm={trainer.employee_id.lower()}', **self.auth('director')).status_code, 204)
        self.assertFalse(Employee.objects.filter(pk=trainer.pk).exists())
        self.assertFalse(User.objects.filter(email='trainer@agenticx.co.in').exists())
        self.assertFalse(AttendanceRecord.objects.filter(employee_id=trainer.pk).exists())
        # Director can't delete the Admin; nobody deletes themselves; the only Director stays
        admin, director = self.emps['admin'], self.emps['director']
        self.assertEqual(self.client.delete(f'/api/v1/org/employees/{admin.id}/?confirm={admin.employee_id}', **self.auth('director')).status_code, 403)
        self.assertEqual(self.client.delete(f'/api/v1/org/employees/{admin.id}/?confirm={admin.employee_id}', **self.auth('admin')).status_code, 403)
        self.assertEqual(self.client.delete(f'/api/v1/org/employees/{director.id}/?confirm={director.employee_id}', **self.auth('director')).status_code, 403)
        self.assertEqual(self.client.delete(f'/api/v1/org/employees/{director.id}/?confirm={director.employee_id}', **self.auth('admin')).status_code, 400)
        # Admin deletes staff too
        intern = self.emps['intern']
        self.assertEqual(self.client.delete(f'/api/v1/org/employees/{intern.id}/?confirm={intern.employee_id}', **self.auth('admin')).status_code, 204)

    def test_delete_refused_with_history_and_warnings(self):
        """Owner, 17 Dec 2026 ("fix all gap"): people with classes or a finalised salary slip can't be
        deleted (set Resigned instead); open tasks given only to them are warned about."""
        from datetime import timedelta
        from apps.training.models import Course, Batch, ClassSchedule
        from apps.tasks.models import Task
        trainer = self.emps['trainer']
        url = f'/api/v1/org/employees/{trainer.id}/'
        course = Course.objects.create(course_code='C-DEL', title='C')
        batch = Batch.objects.create(batch_id='B-DEL', name='B', course=course,
                                     start_date=date.today() - timedelta(days=5), end_date=date.today() + timedelta(days=30))
        cls = ClassSchedule.objects.create(batch=batch, trainer=trainer, topic='T', scheduled_date=date.today(),
                                           start_time='10:00', end_time='11:00')
        chk = self.client.get(f'{url}delete-check/', **self.auth('director')).json()
        self.assertFalse(chk['can_delete'])
        self.assertIn('class', chk['blocks'][0])
        r = self.client.delete(f'{url}?confirm={trainer.employee_id}', **self.auth('director'))
        self.assertEqual(r.status_code, 400)
        self.assertIn('Resigned', r.json()['detail'])
        self.assertTrue(Employee.objects.filter(pk=trainer.pk).exists())
        self.assertEqual(self.client.get(f'{url}delete-check/', **self.auth('intern')).status_code, 403)
        # Without classes: allowed, with warnings about the open task and the batch
        cls.delete()
        batch.assigned_trainers.add(trainer)
        t = Task.objects.create(task_code='TSK-DEL-1', title='x', description='x', due_date=date.today())
        t.assignees.add(trainer)
        chk = self.client.get(f'{url}delete-check/', **self.auth('director')).json()
        self.assertTrue(chk['can_delete'])
        self.assertTrue(any('TSK-DEL-1' in w for w in chk['warnings']))
        self.assertTrue(any('B-DEL' in w for w in chk['warnings']))
        self.assertEqual(self.client.delete(f'{url}?confirm={trainer.employee_id}', **self.auth('director')).status_code, 204)
        self.assertTrue(Task.objects.filter(pk=t.pk).exists())
        # A finalised salary slip also blocks; a draft one doesn't
        from apps.payroll.models import PayrollRun, Payslip
        intern = self.emps['intern']
        run = PayrollRun.objects.create(month=date(2026, 11, 1), status='DRAFT')
        Payslip.objects.create(run=run, employee=intern, monthly_salary=10000, per_day=333)
        iurl = f'/api/v1/org/employees/{intern.id}/'
        self.assertTrue(self.client.get(f'{iurl}delete-check/', **self.auth('admin')).json()['can_delete'])
        run.status = 'FINALIZED'
        run.save()
        chk = self.client.get(f'{iurl}delete-check/', **self.auth('admin')).json()
        self.assertFalse(chk['can_delete'])
        self.assertIn('salary slip', chk['blocks'][0])

    def test_custom_roles(self):
        """Owner, 18 Dec 2026 (option A): Director/Admin add a role name that works like a built-in role."""
        url = '/api/v1/org/custom-roles/'
        self.assertEqual(self.client.post(url, {'name': 'Accountant', 'base_role': 'receptionist'}, content_type='application/json', **self.auth('intern')).status_code, 403)
        r = self.client.post(url, {'name': 'Accountant', 'base_role': 'receptionist'}, content_type='application/json', **self.auth('director'))
        self.assertEqual(r.status_code, 201, r.content)
        cr = r.json()['id']
        self.assertEqual(self.client.post(url, {'name': 'accountant', 'base_role': 'trainer'}, content_type='application/json', **self.auth('admin')).status_code, 400)
        self.assertEqual(self.client.post(url, {'name': 'Trainer', 'base_role': 'trainer'}, content_type='application/json', **self.auth('admin')).status_code, 400)
        self.assertEqual(self.client.post(url, {'name': 'Boss', 'base_role': 'director'}, content_type='application/json', **self.auth('admin')).status_code, 400)
        # Add an employee with it: the login gets the base role, the card shows the new name
        r = self.new_emp('director', role='receptionist', custom_role=cr, email='acc@example.com')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(User.objects.get(email='acc@example.com').role, 'receptionist')
        self.assertEqual(r.json()['role_label'], 'Accountant')
        emp_url = f"/api/v1/org/employees/{r.json()['id']}/"
        # "Works like" changed -> the login follows
        self.assertEqual(self.client.patch(f'{url}{cr}/', {'base_role': 'manager'}, content_type='application/json', **self.auth('admin')).status_code, 200)
        self.assertEqual(User.objects.get(email='acc@example.com').role, 'manager')
        # Back to a built-in role
        r = self.client.patch(emp_url, {'role': 'trainer', 'custom_role': None}, content_type='application/json', **self.auth('director'))
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['role_label'], 'Trainer')
        self.assertEqual(User.objects.get(email='acc@example.com').role, 'trainer')
        # A custom role on the trainer record: the custom role's base wins over a stale role value
        r = self.client.patch(emp_url, {'role': 'trainer', 'custom_role': cr}, content_type='application/json', **self.auth('director'))
        self.assertEqual(User.objects.get(email='acc@example.com').role, 'manager')
        self.assertEqual(r.json()['role_label'], 'Accountant')

    def test_custom_role_name_shown_everywhere(self):
        """18 Dec 2026 gap fix: the added role's name in the welcome email, the update note, /auth/me,
        the missing reports list; and it can be renamed or hidden."""
        cr = self.client.post('/api/v1/org/custom-roles/', {'name': 'Accountant', 'base_role': 'receptionist'},
                              content_type='application/json', **self.auth('director')).json()['id']
        mail.outbox.clear()
        r = self.new_emp('director', role='receptionist', custom_role=cr, email='acc@example.com', date_of_joining='2024-01-01')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertIn('Accountant', mail.outbox[-1].body)
        u = User.objects.get(email='acc@example.com')
        self.assertEqual(u.role_name(), 'Accountant')
        # rename + hide
        self.assertEqual(self.client.patch(f'/api/v1/org/custom-roles/{cr}/', {'name': 'Accounts Executive', 'is_active': False},
                                           content_type='application/json', **self.auth('admin')).status_code, 200)
        u.refresh_from_db()
        self.assertEqual(User.objects.get(pk=u.pk).role_name(), 'Accounts Executive')
        # the change note names the new role when switching to a built-in one
        mail.outbox.clear()
        emp_url = f"/api/v1/org/employees/{r.json()['id']}/"
        self.client.patch(emp_url, {'role': 'receptionist', 'custom_role': None}, content_type='application/json', **self.auth('director'))
        self.assertIn('Role: Receptionist', mail.outbox[-1].body)

    def test_edit_and_delete_roles_departments_designations(self):
        """Owner, 21 Dec 2026: added roles, departments and designations can be edited and deleted;
        delete only when nobody has it; staff can't change them."""
        h = lambda role: self.auth(role)
        j = 'application/json'
        # in use -> refused, with a hint
        r = self.client.delete(f'/api/v1/org/departments/{self.dept.id}/', **h('director'))
        self.assertEqual(r.status_code, 400)
        self.assertIn('Hide from list', r.json()['detail'])
        self.assertEqual(self.client.delete(f'/api/v1/org/designations/{self.desig.id}/', **h('admin')).status_code, 400)
        # rename + hide
        r = self.client.patch(f'/api/v1/org/departments/{self.dept.id}/', {'name': 'Training & Placement', 'is_active': False},
                              content_type=j, **h('admin'))
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(Department.objects.get(pk=self.dept.id).name, 'Training & Placement')
        # a hidden one can't be added again, and the message says how to bring it back
        r = self.client.post('/api/v1/org/departments/', {'name': 'training & placement'}, content_type=j, **h('director'))
        self.assertEqual(r.status_code, 400)
        self.assertIn('hidden', str(r.json()))
        # unused -> deleted (Director and Admin); staff refused
        d2 = Department.objects.create(name='Spare', code='DEPT-SP')
        g2 = Designation.objects.create(title='Spare job', code='DES-SP')
        role = self.client.post('/api/v1/org/custom-roles/', {'name': 'Counsellor', 'base_role': 'receptionist'},
                                content_type=j, **h('director')).json()
        self.assertEqual(self.client.delete(f'/api/v1/org/departments/{d2.id}/', **h('intern')).status_code, 403)
        self.assertEqual(self.client.delete(f'/api/v1/org/departments/{d2.id}/', **h('director')).status_code, 204)
        self.assertEqual(self.client.delete(f'/api/v1/org/designations/{g2.id}/', **h('admin')).status_code, 204)
        # a role someone holds can't be deleted; once free it can (department shown again: hidden ones aren't given out)
        Department.objects.filter(pk=self.dept.pk).update(is_active=True)
        emp = self.new_emp(role='receptionist', custom_role=role['id']).json()
        self.assertEqual(self.client.delete(f"/api/v1/org/custom-roles/{role['id']}/", **h('director')).status_code, 400)
        Employee.objects.filter(pk=emp['id']).update(custom_role=None)
        self.assertEqual(self.client.delete(f"/api/v1/org/custom-roles/{role['id']}/", **h('director')).status_code, 204)

    def test_hidden_items_and_designation_department(self):
        """21 Dec 2026 gap fix: hidden roles/departments/designations aren't given to anyone new (people who
        have one keep it), and a designation of one department isn't given in another."""
        j = 'application/json'
        other = Department.objects.create(name='Accounts', code='DEPT-ACC')
        # designation of Training inside Accounts -> refused
        r = self.new_emp(department=other.id)
        self.assertEqual(r.status_code, 400)
        self.assertIn('designation', r.json())
        # "Any department" designation fits everywhere
        anyjob = Designation.objects.create(title='Helper', code='DES-HLP')
        self.assertEqual(self.new_emp(department=other.id, designation=anyjob.id).status_code, 201)
        # hidden items: refused for new people
        Department.objects.filter(pk=self.dept.pk).update(is_active=False)
        r = self.new_emp(email='two@example.com', phone='9496000002')
        self.assertEqual(r.status_code, 400)
        self.assertIn('hidden', str(r.json()['department']))
        cr = self.client.post('/api/v1/org/custom-roles/', {'name': 'Counsellor', 'base_role': 'receptionist'},
                              content_type=j, **self.auth('director')).json()['id']
        self.client.patch(f'/api/v1/org/custom-roles/{cr}/', {'is_active': False}, content_type=j, **self.auth('director'))
        r = self.new_emp(email='three@example.com', department=other.id, designation=anyjob.id, custom_role=cr)
        self.assertEqual(r.status_code, 400)
        self.assertIn('role', r.json())
        # someone who already has the hidden department keeps it when their form is saved
        t = self.emps['trainer']
        r = self.client.patch(f'/api/v1/org/employees/{t.id}/', {'department': self.dept.id, 'designation': self.desig.id,
                              'phone': '9876543299'}, content_type=j, **self.auth('director'))
        self.assertEqual(r.status_code, 200, r.content)

    def test_designation_move_keeps_departments_matching(self):
        """21 Dec 2026: a designation can't be moved to a department when people with it are elsewhere."""
        other = Department.objects.create(name='Accounts', code='DEPT-ACC')
        j = 'application/json'
        r = self.client.patch(f'/api/v1/org/designations/{self.desig.id}/', {'department': other.id}, content_type=j, **self.auth('director'))
        self.assertEqual(r.status_code, 400)
        self.assertIn('another department', str(r.json()))
        r = self.client.patch(f'/api/v1/org/designations/{self.desig.id}/', {'department': None}, content_type=j, **self.auth('director'))
        self.assertEqual(r.status_code, 200, r.content)

    def test_custom_role_changes_are_audited(self):
        """18 Dec 2026 gap fix: added roles and the access changes they cause are in the Audit Log;
        /auth/me gives the current role so the menu can refresh."""
        from apps.audit.models import AuditLog
        cr = self.client.post('/api/v1/org/custom-roles/', {'name': 'Accountant', 'base_role': 'receptionist'},
                              content_type='application/json', **self.auth('director')).json()['id']
        self.assertTrue(AuditLog.objects.filter(module='Employees', target_id=str(cr), action__icontains='created').exists())
        self.new_emp('director', role='receptionist', custom_role=cr, email='acc@example.com')
        u = User.objects.get(email='acc@example.com')
        AuditLog.objects.all().delete()
        self.client.patch(f'/api/v1/org/custom-roles/{cr}/', {'base_role': 'trainer'}, content_type='application/json', **self.auth('admin'))
        self.assertTrue(AuditLog.objects.filter(target_id=str(cr), action__icontains='updated').exists())
        user_entry = AuditLog.objects.filter(target_id=str(u.pk), changes__has_key='role').first() \
            or next((e for e in AuditLog.objects.filter(target_id=str(u.pk)) if 'role' in (e.changes or {})), None)
        self.assertIsNotNone(user_entry)
        self.assertEqual(self.client.get('/api/v1/auth/me/', **self.auth('director')).json()['role_label'], 'Director')
