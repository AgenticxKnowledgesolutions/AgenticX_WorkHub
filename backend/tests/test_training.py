"""LMS & Training access rules (owner decision, 17 Nov 2026).

- Director manages courses, batches (incl. past/completed), trainer assignment, classes, substitutes, students.
- Admin views everything, view only.
- Trainer sees only own batches/students/classes; records completion of own classes on/after the date.
- Manager, Receptionist, Intern: no access.
"""
from datetime import date, timedelta
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, Client

from apps.accounts.models import User
from apps.employees.models import Department, Designation, Employee
from apps.leave.models import LeaveType, LeaveRequest
from apps.training.models import Course, Batch, ClassSchedule, Student

PASSWORD = 'AgenticX@2026'
TODAY = date.today()


class TrainingRulesTest(TestCase):
    def setUp(self):
        self.client = Client()
        dept = Department.objects.create(name='AI', code='DEPT-AI')
        desig = Designation.objects.create(title='Staff', code='DES-STF', department=dept)
        self.emps = {}
        roles = ['director', 'admin', 'manager', 'trainer', 'trainer2', 'receptionist', 'intern']
        for i, key in enumerate(roles, start=1):
            role = 'trainer' if key == 'trainer2' else key
            user = User.objects.create_user(username=key, email=f'{key}@agenticx.co.in', password=PASSWORD, role=role)
            self.emps[key] = Employee.objects.create(
                employee_id=f'AKSKL0200{i}', user=user, full_name=key.title(), email=user.email,
                date_of_joining=date(2024, 1, 1), department=dept, designation=desig,
            )
        self.course = Course.objects.create(course_code='CRS-1', title='Data Science')
        self.batch1 = Batch.objects.create(batch_id='B1', name='Batch 1', course=self.course,
                                           start_date=TODAY - timedelta(days=30), end_date=TODAY + timedelta(days=60))
        self.batch1.assigned_trainers.add(self.emps['trainer'])
        self.batch2 = Batch.objects.create(batch_id='B2', name='Batch 2', course=self.course,
                                           start_date=TODAY - timedelta(days=30), end_date=TODAY + timedelta(days=60))
        self.batch2.assigned_trainers.add(self.emps['trainer2'])
        Student.objects.create(batch=self.batch1, name='Student A', phone='111', email='a@x.com')
        Student.objects.create(batch=self.batch2, name='Student B', phone='222', email='b@x.com')
        self._tokens = {}

    def auth(self, key):
        if key not in self._tokens:
            r = self.client.post('/api/v1/auth/login/', {'email': f'{key}@agenticx.co.in', 'password': PASSWORD},
                                 content_type='application/json')
            self._tokens[key] = r.json()['token']
        return {'HTTP_AUTHORIZATION': f'Token {self._tokens[key]}'}

    def get(self, url, key):
        data = self.client.get(url, **self.auth(key)).json()
        return data.get('results', data) if isinstance(data, dict) else data

    def post(self, url, key, data=None):
        return self.client.post(url, data or {}, content_type='application/json', **self.auth(key))

    def make_class(self, batch=None, trainer='trainer', day=None, start='10:00', end='12:00', key='director', topic='Intro'):
        return self.post('/api/v1/training/classes/', key, {
            'batch': (batch or self.batch1).id, 'trainer': self.emps[trainer].id, 'topic': topic,
            'scheduled_date': str(day or TODAY), 'start_time': start, 'end_time': end,
        })

    # ----- visibility -----

    def test_visibility_by_role(self):
        for key in ['director', 'admin']:
            self.assertEqual(len(self.get('/api/v1/training/batches/', key)), 2, key)
            self.assertEqual(len(self.get('/api/v1/training/students/', key)), 2, key)
        self.assertEqual([b['batch_id'] for b in self.get('/api/v1/training/batches/', 'trainer')], ['B1'])
        self.assertEqual([s['name'] for s in self.get('/api/v1/training/students/', 'trainer')], ['Student A'])
        for key in ['manager', 'receptionist', 'intern']:
            self.assertEqual(len(self.get('/api/v1/training/batches/', key)), 0, key)
            self.assertEqual(len(self.get('/api/v1/training/students/', key)), 0, key)
            self.assertEqual(len(self.get('/api/v1/training/courses/', key)), 0, key)
            self.assertEqual(len(self.get('/api/v1/training/classes/', key)), 0, key)

    def test_trainer_sees_own_classes_incl_substitute(self):
        c1 = self.make_class(self.batch1, 'trainer').json()['id']
        c2 = self.make_class(self.batch2, 'trainer2', start='14:00', end='15:00').json()['id']
        self.assertEqual({c['id'] for c in self.get('/api/v1/training/classes/', 'trainer')}, {c1})
        self.post(f'/api/v1/training/classes/{c2}/substitute/', 'director',
                  {'substitute_trainer_id': self.emps['trainer'].id, 'substitution_reason': 'Leave'})
        self.assertEqual({c['id'] for c in self.get('/api/v1/training/classes/', 'trainer')}, {c1, c2})

    # ----- who can change -----

    def test_only_director_changes(self):
        new_batch = {'batch_id': 'OLD-2024', 'name': 'Past batch', 'course': self.course.id,
                     'start_date': '2024-01-01', 'end_date': '2024-04-30', 'status': 'COMPLETED',
                     'student_count': 25, 'assigned_trainers': [self.emps['trainer'].id]}
        for key in ['admin', 'trainer', 'manager', 'intern']:
            self.assertEqual(self.post('/api/v1/training/batches/', key, new_batch).status_code, 403, key)
            self.assertEqual(self.post('/api/v1/training/courses/', key, {'course_code': 'X', 'title': 'X'}).status_code, 403, key)
            self.assertEqual(self.make_class(key=key).status_code, 403, key)
        resp = self.post('/api/v1/training/batches/', 'director', new_batch)
        self.assertEqual(resp.status_code, 201, resp.content)
        self.assertEqual(resp.json()['status'], 'COMPLETED')     # past training kept as Completed
        self.assertEqual(resp.json()['student_count'], 25)       # count allowed when no student list

    def test_batch_trainers_must_be_trainers(self):
        resp = self.client.patch(f'/api/v1/training/batches/{self.batch1.id}/',
                                 {'assigned_trainers': [self.emps['intern'].id]},
                                 content_type='application/json', **self.auth('director'))
        self.assertEqual(resp.status_code, 400)
        resp = self.client.patch(f'/api/v1/training/batches/{self.batch1.id}/',
                                 {'assigned_trainers': [self.emps['trainer'].id, self.emps['trainer2'].id]},
                                 content_type='application/json', **self.auth('director'))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.json()['trainers_detail']), 2)

    def test_delete_rules(self):
        d = self.auth('director')
        # Only the Director may delete
        for key in ['admin', 'trainer', 'manager']:
            self.assertEqual(self.client.delete(f'/api/v1/training/batches/{self.batch1.id}/?confirm=B1', **self.auth(key)).status_code, 403, key)
            self.assertEqual(self.client.delete(f'/api/v1/training/courses/{self.course.id}/', **self.auth(key)).status_code, 403, key)
        # Course in use cannot be deleted
        self.assertEqual(self.client.delete(f'/api/v1/training/courses/{self.course.id}/', **d).status_code, 400)
        # Batch needs the typed Batch ID
        self.assertEqual(self.client.delete(f'/api/v1/training/batches/{self.batch1.id}/', **d).status_code, 400)
        self.assertEqual(self.client.delete(f'/api/v1/training/batches/{self.batch1.id}/?confirm=WRONG', **d).status_code, 400)
        self.make_class()
        self.assertEqual(self.client.delete(f'/api/v1/training/batches/{self.batch1.id}/?confirm=B1', **d).status_code, 204)
        self.assertFalse(Student.objects.filter(batch_id=self.batch1.id).exists())
        self.assertFalse(ClassSchedule.objects.filter(batch_id=self.batch1.id).exists())
        self.assertEqual(self.client.delete(f'/api/v1/training/batches/{self.batch2.id}/?confirm=B2', **d).status_code, 204)
        # Now the course is unused and can be deleted
        self.assertEqual(self.client.delete(f'/api/v1/training/courses/{self.course.id}/', **d).status_code, 204)
        # Students: Director can delete
        b = Batch.objects.create(batch_id='B3', name='B3', course=Course.objects.create(course_code='C2', title='C2'),
                                 start_date=TODAY, end_date=TODAY)
        st = Student.objects.create(batch=b, name='X')
        self.assertEqual(self.client.delete(f'/api/v1/training/students/{st.id}/', **self.auth('trainer')).status_code, 403)
        self.assertEqual(self.client.delete(f'/api/v1/training/students/{st.id}/', **d).status_code, 204)

    # ----- class rules -----

    def test_class_must_use_batch_trainer_and_dates(self):
        self.assertEqual(self.make_class(self.batch1, 'trainer2').status_code, 400)   # not this batch's trainer
        self.assertEqual(self.make_class(day=TODAY + timedelta(days=90)).status_code, 400)  # outside batch dates
        self.assertEqual(self.make_class(start='12:00', end='11:00').status_code, 400)
        self.assertEqual(self.make_class().status_code, 201)

    def test_conflicts_are_blocked(self):
        self.assertEqual(self.make_class(start='10:00', end='12:00').status_code, 201)
        r = self.make_class(start='11:00', end='13:00', topic='Clash')                  # trainer + batch busy
        self.assertEqual(r.status_code, 400)
        self.assertIn('conflict', str(r.json()).lower())
        self.batch2.assigned_trainers.add(self.emps['trainer'])
        self.assertEqual(self.make_class(self.batch2, 'trainer', start='11:00', end='13:00').status_code, 400)  # trainer busy
        lt = LeaveType.objects.create(name='Casual Leave', code='CL')
        LeaveRequest.objects.create(employee=self.emps['trainer'], leave_type=lt, start_date=TODAY + timedelta(days=1),
                                    end_date=TODAY + timedelta(days=1), reason='x', status='APPROVED')
        r = self.make_class(day=TODAY + timedelta(days=1))
        self.assertEqual(r.status_code, 400)
        self.assertIn('leave', str(r.json()).lower())

    def test_completion_rules(self):
        today_cls = self.make_class().json()['id']
        future_cls = self.make_class(day=TODAY + timedelta(days=2)).json()['id']
        other_cls = self.make_class(self.batch2, 'trainer2', start='14:00', end='15:00').json()['id']
        url = '/api/v1/training/classes/{}/complete/'
        self.assertEqual(self.post(url.format(future_cls), 'trainer', {'students_present_count': 1}).status_code, 400)  # future
        self.assertEqual(self.post(url.format(other_cls), 'trainer', {'students_present_count': 1}).status_code, 404)   # not theirs
        self.assertEqual(self.post(url.format(today_cls), 'admin', {'students_present_count': 1}).status_code, 403)
        self.assertEqual(self.post(url.format(today_cls), 'trainer', {'students_present_count': 'abc'}).status_code, 400)
        self.assertEqual(self.post(url.format(today_cls), 'trainer', {'students_present_count': 5}).status_code, 400)   # > 1 student
        r = self.post(url.format(today_cls), 'trainer', {'students_present_count': 1, 'completion_notes': 'Done'})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['status'], 'COMPLETED')
        self.assertEqual(self.post(url.format(today_cls), 'trainer', {'students_present_count': 1}).status_code, 400)  # twice

    def test_cancel_and_substitute_director_only(self):
        cid = self.make_class().json()['id']
        self.assertEqual(self.post(f'/api/v1/training/classes/{cid}/cancel/', 'trainer', {'reason': 'x'}).status_code, 403)
        self.assertEqual(self.post(f'/api/v1/training/classes/{cid}/substitute/', 'admin',
                                   {'substitute_trainer_id': self.emps['trainer2'].id, 'substitution_reason': 'x'}).status_code, 403)
        self.assertEqual(self.post(f'/api/v1/training/classes/{cid}/substitute/', 'director',
                                   {'substitute_trainer_id': self.emps['intern'].id, 'substitution_reason': 'x'}).status_code, 400)
        self.assertEqual(self.post(f'/api/v1/training/classes/{cid}/cancel/', 'director').status_code, 400)  # reason required
        self.assertEqual(self.post(f'/api/v1/training/classes/{cid}/cancel/', 'director', {'reason': 'Holiday'}).status_code, 200)

    # ----- students -----

    def test_students_director_only_and_count_synced(self):
        r = self.post('/api/v1/training/students/', 'trainer', {'batch': self.batch1.id, 'name': 'New'})
        self.assertEqual(r.status_code, 403)
        r = self.post('/api/v1/training/students/', 'director', {'batch': self.batch1.id, 'name': 'New', 'phone': '333'})
        self.assertEqual(r.status_code, 201)
        self.batch1.refresh_from_db()
        self.assertEqual(self.batch1.student_count, 2)

    def test_import_students_csv_and_xlsx(self):
        csv_file = SimpleUploadedFile('s.csv', b'Name,Phone,Email\nRavi,999,ravi@x.com\nStudent A,111,a@x.com\n,,\n')
        r = self.client.post(f'/api/v1/training/batches/{self.batch1.id}/import-students/', {'file': csv_file}, **self.auth('director'))
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual((r.json()['added'], r.json()['skipped']), (1, 1))

        import openpyxl
        wb = openpyxl.Workbook()
        wb.active.append(['Student Name', 'Mobile', 'Email ID'])
        wb.active.append(['Meera', '888', 'meera@x.com'])
        buf = BytesIO(); wb.save(buf)
        xlsx = SimpleUploadedFile('s.xlsx', buf.getvalue())
        r = self.client.post(f'/api/v1/training/batches/{self.batch1.id}/import-students/', {'file': xlsx}, **self.auth('director'))
        self.assertEqual(r.json()['added'], 1)
        self.batch1.refresh_from_db()
        self.assertEqual(self.batch1.student_count, 3)

        bad = SimpleUploadedFile('s.csv', b'Name\nX\n')
        self.assertEqual(self.client.post(f'/api/v1/training/batches/{self.batch1.id}/import-students/', {'file': bad}, **self.auth('trainer')).status_code, 403)

    def test_training_csv_scope(self):
        self.make_class(topic='Mine')
        self.make_class(self.batch2, 'trainer2', start='14:00', end='15:00', topic='Theirs')
        text = self.client.get('/api/v1/analytics/export/training/', **self.auth('trainer')).content.decode()
        self.assertIn('Mine', text)
        self.assertNotIn('Theirs', text)
        self.assertEqual(self.client.get('/api/v1/analytics/export/training/', **self.auth('intern')).status_code, 403)

    def test_batch_and_student_details_saved(self):
        r = self.client.patch(f'/api/v1/training/batches/{self.batch1.id}/', {
            'class_timing': '10:00 AM - 1:00 PM', 'class_days': 'Mon - Fri', 'mode': 'HYBRID', 'venue': 'Kochi, Room 2',
        }, content_type='application/json', **self.auth('director'))
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual((r.json()['mode'], r.json()['venue']), ('HYBRID', 'Kochi, Room 2'))

        r = self.post('/api/v1/training/students/', 'director', {
            'batch': self.batch1.id, 'name': 'Anu', 'phone': '444', 'qualification': 'B.Tech, CUSAT', 'city': 'Kochi',
            'enrolled_on': str(TODAY), 'status': 'DROPPED', 'certificate_issued_on': None,
        })
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual((r.json()['status'], r.json()['city']), ('DROPPED', 'Kochi'))

        csv_file = SimpleUploadedFile('s.csv', b'Name,Phone,Email,College,City\nVinu,555,vinu@x.com,MG University,Thrissur\n')
        self.client.post(f'/api/v1/training/batches/{self.batch1.id}/import-students/', {'file': csv_file}, **self.auth('director'))
        st = Student.objects.get(name='Vinu')
        self.assertEqual((st.qualification, st.city, st.enrolled_on), ('MG University', 'Thrissur', self.batch1.start_date))

    def test_student_inactive_status(self):
        st = Student.objects.get(name='Student A')
        r = self.client.patch(f'/api/v1/training/students/{st.id}/', {'status': 'INACTIVE'},
                              content_type='application/json', **self.auth('director'))
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['status'], 'INACTIVE')

    def test_load_website_courses_command(self):
        from django.core.management import call_command
        Course.objects.create(course_code='AGX-CRS-DS', title='Demo')
        call_command('load_website_courses', '--remove-demo', stdout=BytesIO() and __import__('io').StringIO())
        call_command('load_website_courses', stdout=__import__('io').StringIO())  # second run must not duplicate
        # Owner's official list (18 Nov 2026): 12 courses + 2 internships
        self.assertEqual(Course.objects.filter(course_code__startswith='AKS-', program_type='COURSE').count(), 12)
        self.assertEqual(set(Course.objects.filter(program_type='INTERNSHIP').values_list('course_code', flat=True)),
                         {'AKS-INT-AI_ML', 'AKS-INT-PFS'})
        self.assertFalse(Course.objects.filter(course_code='AGX-CRS-DS').exists())
        self.assertEqual(Course.objects.get(course_code='AKS-PFS').title, 'Full-Stack Development (Python)')
        # create-only items keep edits made in the app
        Course.objects.filter(course_code='AKS-TP').update(description='Edited in app')
        call_command('load_website_courses', stdout=__import__('io').StringIO())
        self.assertEqual(Course.objects.get(course_code='AKS-TP').description, 'Edited in app')

    def test_course_mode_is_a_fixed_choice(self):
        url = f'/api/v1/training/courses/{self.course.id}/'
        h = self.auth('director')
        self.assertEqual(self.client.patch(url, {'delivery_mode': 'ONLINE'}, content_type='application/json', **h).status_code, 200)
        self.assertEqual(self.client.patch(url, {'delivery_mode': 'Offline + Labs'}, content_type='application/json', **h).status_code, 400)

    def test_batch_status_follows_dates(self):
        mk = lambda bid, start, end, status: Batch.objects.create(
            batch_id=bid, name=bid, course=self.course, start_date=start, end_date=end, status=status)
        self.assertEqual(mk('S1', TODAY + timedelta(days=5), TODAY + timedelta(days=30), 'COMPLETED').status, 'UPCOMING')
        self.assertEqual(mk('S2', TODAY - timedelta(days=60), TODAY - timedelta(days=1), 'ONGOING').status, 'COMPLETED')
        self.assertEqual(mk('S3', TODAY - timedelta(days=1), TODAY + timedelta(days=1), 'UPCOMING').status, 'ONGOING')
        paused = mk('S4', TODAY - timedelta(days=60), TODAY - timedelta(days=1), 'PAUSED')
        self.assertEqual(paused.status, 'PAUSED')  # Paused is never changed automatically
        # Days pass: the start date is reached / the end date is passed -> status moves on when batches are listed
        s1 = Batch.objects.get(batch_id='S1')
        Batch.objects.filter(id=s1.id).update(start_date=TODAY - timedelta(days=1))
        Batch.objects.filter(id=self.batch1.id).update(end_date=TODAY - timedelta(days=1))
        self.assertEqual(self.client.get('/api/v1/training/batches/', **self.auth('director')).status_code, 200)
        self.assertEqual(Batch.objects.get(id=s1.id).status, 'ONGOING')
        self.assertEqual(Batch.objects.get(id=self.batch1.id).status, 'COMPLETED')
        self.assertEqual(Batch.objects.get(id=paused.id).status, 'PAUSED')

    def test_substitute_sees_class_with_its_program_type(self):
        intern_course = Course.objects.create(course_code='INT-X', title='Internship X', program_type='INTERNSHIP')
        ib = Batch.objects.create(batch_id='IB1', name='IB1', course=intern_course,
                                  start_date=TODAY - timedelta(days=5), end_date=TODAY + timedelta(days=30))
        ib.assigned_trainers.add(self.emps['trainer'])
        cls = ClassSchedule.objects.create(batch=ib, trainer=self.emps['trainer'], substitute_trainer=self.emps['trainer2'],
                                           topic='Sub class', scheduled_date=TODAY, start_time='15:00', end_time='16:00')
        data = self.client.get('/api/v1/training/classes/', **self.auth('trainer2')).json()
        rows = data['results'] if isinstance(data, dict) else data
        row = next(r for r in rows if r['id'] == cls.id)  # substitute (not on the batch) still sees it
        self.assertEqual(row['program_type'], 'INTERNSHIP')
        data = self.client.get('/api/v1/training/batches/', **self.auth('director')).json()
        rows = data['results'] if isinstance(data, dict) else data
        self.assertEqual(next(r for r in rows if r['id'] == ib.id)['program_type'], 'INTERNSHIP')

    # ---------- Generate Classes (weekly timetable), owner request 18 Nov 2026 ----------
    def gen(self, key='director', batch=None, days=(0, 1, 2, 3, 4, 5), start='10:00', end='12:00', trainer='trainer'):
        return self.post(f'/api/v1/training/batches/{(batch or self.batch1).id}/generate-classes/', key, {
            'days': list(days), 'start_time': start, 'end_time': end, 'trainer_id': self.emps[trainer].id})

    def expected_days(self, batch, days):
        d, n = max(batch.start_date, TODAY), 0
        while d <= batch.end_date:
            n += d.weekday() in days
            d += timedelta(days=1)
        return n

    def test_generate_classes_permissions_and_validation(self):
        for key in ['admin', 'trainer', 'manager', 'intern']:
            self.assertEqual(self.gen(key).status_code, 403, key)
        self.assertEqual(self.gen(days=()).status_code, 400)            # no days ticked
        self.assertEqual(self.gen(days=(6,)).status_code, 400)          # Sunday is the weekly off
        self.assertEqual(self.gen(start='12:00', end='10:00').status_code, 400)
        self.assertEqual(self.gen(trainer='trainer2').status_code, 400)  # not this batch's trainer
        old = Batch.objects.create(batch_id='OLD', name='Old', course=self.course,
                                   start_date=TODAY - timedelta(days=60), end_date=TODAY - timedelta(days=1))
        old.assigned_trainers.add(self.emps['trainer'])
        self.assertEqual(self.gen(batch=old).status_code, 400)          # already ended

    def test_generate_classes_creates_whole_timetable(self):
        r = self.gen(days=(0, 2, 4))  # Mon, Wed, Fri
        self.assertEqual(r.status_code, 200, r.content)
        n = self.expected_days(self.batch1, (0, 2, 4))
        self.assertEqual(r.json()['created'], n)
        classes = ClassSchedule.objects.filter(batch=self.batch1)
        self.assertEqual(classes.count(), n)
        self.assertTrue(all(c.scheduled_date.weekday() in (0, 2, 4) and c.scheduled_date >= TODAY for c in classes))
        self.assertTrue(all(c.auto_generated and c.trainer_id == self.emps['trainer'].id for c in classes))
        self.assertEqual(classes.first().topic, 'Session 1')
        b = Batch.objects.get(id=self.batch1.id)
        self.assertEqual((b.schedule_days, b.class_days, b.class_timing), ('0,2,4', 'Mon, Wed, Fri', '10:00 AM - 12:00 PM'))
        # Running again with the same timetable does not duplicate
        self.assertEqual(self.gen(days=(0, 2, 4)).json()['created'], n)
        self.assertEqual(ClassSchedule.objects.filter(batch=self.batch1).count(), n)

    def test_generate_classes_skips_clashes_and_leave(self):
        # find the next two days the generator would use (Mon-Sat)
        d, use = TODAY + timedelta(days=1), []
        while len(use) < 2:
            if d.weekday() < 6:
                use.append(d)
            d += timedelta(days=1)
        self.assertEqual(self.make_class(self.batch2, 'trainer2', day=use[0]).status_code, 201)
        # trainer busy with another batch on use[0]: give trainer a class on batch2 too
        self.batch2.assigned_trainers.add(self.emps['trainer'])
        ClassSchedule.objects.create(batch=self.batch2, trainer=self.emps['trainer'], topic='Other', scheduled_date=use[0],
                                     start_time='11:00', end_time='13:00')
        lt = LeaveType.objects.create(name='Casual', code='CL2')
        LeaveRequest.objects.create(employee=self.emps['trainer'], leave_type=lt, start_date=use[1], end_date=use[1],
                                    reason='x', status='APPROVED')
        r = self.gen().json()
        skipped = {x['date'] for x in r['skipped']}
        self.assertEqual(skipped, {str(use[0]), str(use[1])})
        self.assertFalse(ClassSchedule.objects.filter(batch=self.batch1, scheduled_date__in=use).exists())

    def test_regenerate_keeps_hand_made_changes(self):
        self.gen(days=(0, 1, 2, 3, 4, 5))
        future = list(ClassSchedule.objects.filter(batch=self.batch1, scheduled_date__gt=TODAY).order_by('scheduled_date')[:3])
        edited, cancelled, subbed = future
        h = self.auth('director')
        r = self.client.patch(f'/api/v1/training/classes/{edited.id}/', {'topic': 'Special guest lecture'},
                              content_type='application/json', **h)
        self.assertEqual(r.status_code, 200, r.content)
        self.post(f'/api/v1/training/classes/{cancelled.id}/cancel/', 'director', {'reason': 'Holiday'})
        self.batch1.assigned_trainers.add(self.emps['trainer2'])
        r = self.post(f'/api/v1/training/classes/{subbed.id}/substitute/', 'director',
                      {'substitute_trainer_id': self.emps['trainer2'].id, 'substitution_reason': 'Sick'})
        self.assertEqual(r.status_code, 200, r.content)
        # New timetable: afternoons, Mon-Fri only
        r = self.gen(days=(0, 1, 2, 3, 4), start='14:00', end='16:00')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(ClassSchedule.objects.get(id=edited.id).topic, 'Special guest lecture')
        self.assertEqual(ClassSchedule.objects.get(id=cancelled.id).status, 'CANCELLED')
        self.assertEqual(ClassSchedule.objects.get(id=subbed.id).substitute_trainer_id, self.emps['trainer2'].id)
        touched = {edited.id, cancelled.id, subbed.id}
        others = ClassSchedule.objects.filter(batch=self.batch1, auto_generated=True).exclude(id__in=touched)
        self.assertTrue(others.exists())
        self.assertTrue(all(c.start_time.strftime('%H:%M') == '14:00' and c.scheduled_date.weekday() < 5 for c in others))


    def test_only_trainer_marks_completed_with_topics_and_director_sees_them(self):
        cid = self.make_class().json()['id']
        url = f'/api/v1/training/classes/{cid}/complete/'
        self.assertEqual(self.post(url, 'director', {'students_present_count': 1, 'completion_notes': 'x'}).status_code, 403)
        self.assertEqual(self.post(url, 'trainer', {'students_present_count': 1}).status_code, 400)   # topics required
        r = self.post(url, 'trainer', {'students_present_count': 1, 'completion_notes': 'Pandas groupby, merge'})
        self.assertEqual(r.status_code, 200, r.content)
        rows = self.get('/api/v1/training/classes/', 'director')
        c = next(x for x in rows if x['id'] == cid)
        self.assertEqual(c['completion_notes'], 'Pandas groupby, merge')
        self.assertEqual(c['completed_by_name'], self.emps['trainer'].full_name)
        self.assertTrue(c['completed_at'])

    def test_director_can_set_batch_status_by_hand(self):
        url = f'/api/v1/training/batches/{self.batch1.id}/'   # dates make it Ongoing
        r = self.client.patch(url, {'status': 'COMPLETED', 'status_locked': True}, content_type='application/json', **self.auth('director'))
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['status'], 'COMPLETED')
        self.get('/api/v1/training/batches/', 'director')       # list refresh must not undo it
        self.assertEqual(Batch.objects.get(id=self.batch1.id).status, 'COMPLETED')
        r = self.client.patch(url, {'status': 'UPCOMING', 'status_locked': False}, content_type='application/json', **self.auth('director'))
        self.assertEqual(r.json()['status'], 'ONGOING')          # back to automatic (from the dates)
