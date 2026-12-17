"""Documents (requirement 4.12; owner decisions 26 Nov 2026)."""
import shutil
import tempfile
from datetime import date

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, Client, override_settings

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.documents.models import DocumentCategory, DocumentFile
from apps.employees.models import Employee

PASSWORD = 'AgenticX@2026'
PDF = b'%PDF-1.4\n%test\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF'
TMP = tempfile.mkdtemp(prefix='workhub_test_files_')


@override_settings(PRIVATE_FILES_ROOT=TMP)
class DocumentRulesTest(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP, ignore_errors=True)

    def setUp(self):
        self.client = Client()
        self.emps = {}
        for i, role in enumerate(['director', 'admin', 'manager', 'trainer', 'intern', 'receptionist'], start=1):
            u = User.objects.create_user(username=role, email=f'{role}@agenticx.co.in', password=PASSWORD, role=role)
            self.emps[role] = Employee.objects.create(employee_id=f'AKSKL0200{i}', user=u, full_name=role.title(),
                                                      email=u.email, date_of_joining=date(2024, 1, 1))
        self.cat = DocumentCategory.objects.create(name='Policies', code='CAT-POL')
        self._t = {}

    def h(self, role):
        if role not in self._t:
            r = self.client.post('/api/v1/auth/login/', {'email': f'{role}@agenticx.co.in', 'password': PASSWORD},
                                 content_type='application/json')
            self._t[role] = r.json()['token']
        return {'HTTP_AUTHORIZATION': f'Token {self._t[role]}'}

    def upload(self, role, content=PDF, name='policy.pdf', **data):
        payload = {'title': 'Leave policy', 'kind': 'COMPANY', 'category': self.cat.id, 'access_role': 'ALL', **data,
                   'upload': SimpleUploadedFile(name, content)}
        return self.client.post('/api/v1/docs/files/', payload, **self.h(role))

    def titles(self, role, extra=''):
        d = self.client.get(f'/api/v1/docs/files/{extra}', **self.h(role)).json()
        return {x['title'] for x in d.get('results', d)}

    def test_company_upload_director_admin_only(self):
        for role in ['manager', 'trainer', 'intern']:
            self.assertEqual(self.upload(role).status_code, 403, role)
        for role in ['director', 'admin']:
            r = self.upload(role, title=f'Doc by {role}')
            self.assertEqual(r.status_code, 201, r.content)
            self.assertNotIn('file', r.json())                      # stored path never sent
            self.assertEqual(r.json()['original_name'], 'policy.pdf')

    def test_file_checks(self):
        self.assertEqual(self.upload('director', name='virus.exe').status_code, 400)          # type not allowed
        self.assertEqual(self.upload('director', content=b'MZ\x90\x00fake').status_code, 400)  # renamed, not a real PDF
        big = PDF + b'0' * (10 * 1024 * 1024)
        self.assertEqual(self.upload('director', content=big).status_code, 400)               # > 10 MB
        self.assertEqual(self.upload('director', content=b'name,phone\nA,1\n', name='list.csv').status_code, 201)

    def test_company_visibility_by_access_level(self):
        for level in ['ALL', 'TRAINER', 'MANAGEMENT', 'ADMIN']:
            self.upload('director', title=level, access_role=level)
        self.assertEqual(self.titles('intern'), {'ALL'})
        self.assertEqual(self.titles('trainer'), {'ALL', 'TRAINER'})
        self.assertEqual(self.titles('manager'), {'ALL', 'TRAINER', 'MANAGEMENT'})
        self.assertEqual(self.titles('admin'), {'ALL', 'TRAINER', 'MANAGEMENT', 'ADMIN'})

    def test_employee_documents_private(self):
        r = self.upload('intern', kind='EMPLOYEE', title='My degree', doc_type='CERTIFICATE',
                        owner_employee=self.emps['trainer'].id)       # tries to upload for someone else
        self.assertEqual(r.status_code, 403)
        r = self.upload('intern', kind='EMPLOYEE', title='My degree', doc_type='CERTIFICATE')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()['owner_employee'], self.emps['intern'].id)
        r = self.upload('director', kind='EMPLOYEE', title='Trainer ID', doc_type='ID_PROOF', owner_employee=self.emps['trainer'].id)
        self.assertEqual(r.status_code, 201)
        # 17 Dec 2026: the Admin adds employees of every role, so may upload their files too
        self.assertEqual(self.upload('admin', kind='EMPLOYEE', title='x', owner_employee=self.emps['trainer'].id).status_code, 201)
        self.assertEqual(self.titles('intern'), {'My degree'})
        self.assertEqual(self.titles('trainer'), {'Trainer ID', 'x'})
        self.assertEqual(self.titles('manager'), set())
        self.assertEqual(self.titles('admin', '?kind=EMPLOYEE'), {'My degree', 'Trainer ID', 'x'})

    def test_download_checked_and_audited(self):
        doc_id = self.upload('director', title='Secret', access_role='ADMIN').json()['id']
        self.assertEqual(self.client.get(f'/api/v1/docs/files/{doc_id}/download/', **self.h('intern')).status_code, 404)
        r = self.client.get(f'/api/v1/docs/files/{doc_id}/download/', **self.h('admin'))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(b''.join(r.streaming_content), PDF)
        self.assertTrue(AuditLog.objects.filter(action='Document downloaded', target_id=str(doc_id)).exists())
        self.assertEqual(self.client.get('/media/documents/anything.pdf').status_code, 404)   # no public file links

    def test_archive_not_delete(self):
        doc_id = self.upload('director').json()['id']
        self.assertEqual(self.client.post(f'/api/v1/docs/files/{doc_id}/archive/', {}, content_type='application/json', **self.h('intern')).status_code, 403)
        self.assertEqual(self.client.post(f'/api/v1/docs/files/{doc_id}/archive/', {}, content_type='application/json', **self.h('admin')).status_code, 200)
        self.assertEqual(self.titles('intern'), set())                 # hidden once archived
        self.assertIn('Leave policy', self.titles('director', '?archived=1'))
        self.assertTrue(DocumentFile.objects.filter(id=doc_id).exists())

    def test_delete_permanently(self):
        import os
        doc_id = self.upload('director').json()['id']
        path = DocumentFile.objects.get(id=doc_id).file.path
        self.assertTrue(os.path.exists(path))
        self.assertEqual(self.client.delete(f'/api/v1/docs/files/{doc_id}/', **self.h('intern')).status_code, 403)
        self.assertEqual(self.client.delete(f'/api/v1/docs/files/{doc_id}/', **self.h('director')).status_code, 204)
        self.assertFalse(DocumentFile.objects.filter(id=doc_id).exists())
        self.assertFalse(os.path.exists(path))                         # stored file removed too
        # the employee deletes their own file; others can't; the Admin can delete an archived one
        mine = self.upload('intern', kind='EMPLOYEE', title='Mine', doc_type='CERTIFICATE').json()['id']
        self.assertEqual(self.client.delete(f'/api/v1/docs/files/{mine}/', **self.h('trainer')).status_code, 404)
        self.assertEqual(self.client.delete(f'/api/v1/docs/files/{mine}/', **self.h('intern')).status_code, 204)
        old = self.upload('director', title='Old').json()['id']
        self.client.post(f'/api/v1/docs/files/{old}/archive/', {}, content_type='application/json', **self.h('director'))
        self.assertEqual(self.client.delete(f'/api/v1/docs/files/{old}/', **self.h('admin')).status_code, 204)


class DirectorDoesNotSeeAdminDocsTest(TestCase):
    """Owner, 9 Dec 2026: Employee Documents for the Director leave out the Admin."""

    def test_admin_docs_hidden_from_director(self):
        from datetime import date
        from django.core.files.uploadedfile import SimpleUploadedFile
        from apps.accounts.models import User
        from apps.employees.models import Employee
        from apps.documents.models import DocumentFile
        emps = {}
        for i, role in enumerate(['director', 'admin', 'intern'], start=1):
            u = User.objects.create_user(username=role, email=f'{role}@x.in', password='AgenticX@2026', role=role)
            emps[role] = Employee.objects.create(employee_id=f'AKSKL0900{i}', user=u, full_name=role.title(),
                                                 email=u.email, date_of_joining=date(2024, 1, 1))
        for role in ('admin', 'intern'):
            DocumentFile.objects.create(kind='EMPLOYEE', owner_employee=emps[role], doc_type='ID_PROOF', title=role,
                                        original_name='a.pdf', file_size=10, file='x/a.pdf', access_role='ADMIN')
        def tok(role):
            t = self.client.post('/api/v1/auth/login/', {'email': f'{role}@x.in', 'password': 'AgenticX@2026'},
                                 content_type='application/json').json()['token']
            return {'HTTP_AUTHORIZATION': f'Token {t}'}
        d, a = tok('director'), tok('admin')
        rows = self.client.get('/api/v1/docs/files/?kind=EMPLOYEE', **d).json()
        self.assertEqual([x['title'] for x in rows.get('results', rows)], ['intern'])
        rows = self.client.get('/api/v1/docs/files/?kind=EMPLOYEE', **a).json()
        self.assertEqual(len(rows.get('results', rows)), 2)
        people = [p['full_name'] for p in self.client.get('/api/v1/docs/files/employees/', **d).json()]
        self.assertNotIn('Admin', people)
        r = self.client.post('/api/v1/docs/files/', {'kind': 'EMPLOYEE', 'owner_employee': emps['admin'].id, 'doc_type': 'OTHER',
                                                     'title': 't', 'upload': SimpleUploadedFile('a.pdf', b'%PDF-1.4 test', 'application/pdf')}, **d)
        self.assertIn(r.status_code, (400, 403))
