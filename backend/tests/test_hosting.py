"""Render free hosting pieces (10 Dec 2026): online database address, Brevo email, timed-jobs address,
encrypted nightly backups, health check, photo shrinking and online document storage."""
import io
import json
import shutil
import tempfile
from datetime import date
from unittest import mock

from django.core import mail
from django.core.cache import cache
from django.core.mail import EmailMultiAlternatives
from django.test import Client, TestCase, override_settings

from apps.accounts import server_jobs
from apps.accounts.brevo_backend import build_payload
from apps.accounts.emails import real_email_on
from apps.accounts.models import User
from apps.employees.models import Employee
from config.dburl import parse_database_url

PASSWORD = 'Test#Pass2026'


class DatabaseUrlTest(TestCase):
    def test_supabase_session_pooler_address(self):
        db = parse_database_url('postgresql://postgres.abcd:p%40ss%2Fword@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres')
        self.assertEqual(db['ENGINE'], 'django.db.backends.postgresql')
        self.assertEqual(db['USER'], 'postgres.abcd')
        self.assertEqual(db['PASSWORD'], 'p@ss/word')                 # special characters decoded
        self.assertEqual(db['HOST'], 'aws-0-ap-southeast-1.pooler.supabase.com')
        self.assertEqual(db['PORT'], '5432')
        self.assertEqual(db['NAME'], 'postgres')
        self.assertEqual(db['OPTIONS']['sslmode'], 'require')        # always encrypted connection
        with self.assertRaises(ValueError):
            parse_database_url('mysql://x@y/z')


class BrevoEmailTest(TestCase):
    def test_payload_has_html_and_text(self):
        msg = EmailMultiAlternatives('Welcome', 'plain text', 'AgenticX WorkHub <hr@example.com>',
                                     ['Asha <asha@example.com>'])
        msg.attach_alternative('<p>html</p>', 'text/html')
        p = build_payload(msg)
        self.assertEqual(p['sender'], {'email': 'hr@example.com', 'name': 'AgenticX WorkHub'})
        self.assertEqual(p['to'], [{'email': 'asha@example.com', 'name': 'Asha'}])
        self.assertEqual(p['textContent'], 'plain text')
        self.assertEqual(p['htmlContent'], '<p>html</p>')

    @override_settings(EMAIL_BACKEND='apps.accounts.brevo_backend.BrevoEmailBackend', BREVO_API_KEY='k-123')
    def test_sends_through_brevo_web_service(self):
        self.assertTrue(real_email_on())
        resp = mock.MagicMock(status=201)
        resp.__enter__.return_value = resp
        with mock.patch('urllib.request.urlopen', return_value=resp) as op:
            sent = mail.send_mail('Hi', 'Body', 'WorkHub <hr@example.com>', ['a@example.com'])
        self.assertEqual(sent, 1)
        req = op.call_args[0][0]
        self.assertEqual(req.full_url, 'https://api.brevo.com/v3/smtp/email')
        self.assertEqual(req.get_header('Api-key'), 'k-123')
        self.assertEqual(json.loads(req.data)['to'], [{'email': 'a@example.com'}])

    def test_file_backend_is_not_real_email(self):
        with override_settings(EMAIL_BACKEND='apps.accounts.mail_backend.ReadableFileEmailBackend'):
            self.assertFalse(real_email_on())


class JobsAndBackupTest(TestCase):
    def setUp(self):
        cache.clear()
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.files = override_settings(PRIVATE_FILES_ROOT=self.tmp, DOCUMENT_S3=None)
        self.files.enable()
        self.addCleanup(self.files.disable)
        self.client = Client()
        for i, role in enumerate(['admin', 'director'], start=1):
            u = User.objects.create_user(username=role, email=f'{role}@example.com', password=PASSWORD, role=role)
            Employee.objects.create(employee_id=f'AKSKL0200{i}', user=u, full_name=role.title(),
                                    email=u.email, date_of_joining=date(2026, 1, 1))

    def auth(self, role):
        tok = self.client.post('/api/v1/auth/login/', {'email': f'{role}@example.com', 'password': PASSWORD},
                               content_type='application/json').json()['token']
        return {'HTTP_AUTHORIZATION': f'Token {tok}'}

    def test_jobs_address_needs_the_secret(self):
        url = '/api/v1/server/jobs/'
        with override_settings(JOBS_TOKEN=''):
            self.assertEqual(self.client.post(url).status_code, 404)               # switched off
        with override_settings(JOBS_TOKEN='s3cret'):
            self.assertEqual(self.client.post(url, HTTP_X_JOBS_TOKEN='wrong').status_code, 403)
            with mock.patch.object(server_jobs, 'run_backup_if_due', return_value=None):
                r = self.client.post(url, HTTP_X_JOBS_TOKEN='s3cret')
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json()['errors'], [])
            self.assertIn('meeting_reminders', r.json())
            with mock.patch.object(server_jobs, 'run_backup_if_due', return_value=None):
                self.assertEqual(self.client.post(url + '?key=s3cret').status_code, 200)            # in the address
                self.assertEqual(self.client.post(url, HTTP_X_JOBS_TOKEN='s3cret  ').status_code, 200)  # stray spaces
            self.assertEqual(self.client.post(url + '?key=nope').status_code, 403)

    def test_health_check_ignores_host_and_https_rules(self):
        r = self.client.get('/api/v1/server/health/', HTTP_HOST='10.0.0.7')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {'ok': True})

    def test_backup_is_encrypted_restorable_and_old_ones_removed(self):
        storage = server_jobs._storage()
        from django.core.files.base import ContentFile
        storage.save('backups/workhub_2020-01-01.json.gz.enc', ContentFile(b'old'))
        name = server_jobs.run_backup_if_due(force=True)
        self.assertTrue(name.startswith('backups/workhub_'))
        with storage.open(name, 'rb') as fh:
            raw = fh.read()
        self.assertNotIn(b'director@example.com', raw)                  # not readable without the key
        rows = json.loads(server_jobs.read_backup_bytes(raw))
        self.assertTrue(any(r['model'] == 'employees.employee' for r in rows))
        names = [b['name'] for b in server_jobs.list_backups()]
        self.assertNotIn('workhub_2020-01-01.json.gz.enc', names)       # older than 30 days: removed
        self.assertEqual(len(names), 1)

    def test_backup_only_once_a_day_after_8pm(self):
        from django.utils import timezone
        from datetime import datetime
        morning = timezone.make_aware(datetime(2027, 3, 8, 10, 0))
        evening = timezone.make_aware(datetime(2027, 3, 8, 21, 0))
        self.assertIsNone(server_jobs.run_backup_if_due(now=morning))
        self.assertIsNotNone(server_jobs.run_backup_if_due(now=evening))
        self.assertIsNone(server_jobs.run_backup_if_due(now=evening))     # already done today

    def test_only_admin_sees_and_downloads_backups(self):
        url = '/api/v1/admin-tools/backups/'
        self.assertEqual(self.client.get(url, **self.auth('director')).status_code, 403)
        h = self.auth('admin')
        r = self.client.post(url, **h)
        self.assertEqual(r.status_code, 200)
        name = r.json()['backups'][0]['name']
        d = self.client.get(f'{url}{name}/', **h)
        self.assertEqual(d.status_code, 200)
        self.assertEqual(d['Content-Disposition'], f'attachment; filename="{name}"')
        self.assertEqual(self.client.get(f'{url}{name}/', **self.auth('director')).status_code, 403)
        self.assertEqual(self.client.get(f'{url}..%2Fsecret/', **h).status_code, 404)


class PhotoAndStorageTest(TestCase):
    @override_settings(IMAGE_MAX_SIDE=2000)
    def test_big_photo_made_smaller_pdf_untouched(self):
        import os
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile
        from apps.documents.images import shrink_image
        img = Image.frombytes('RGB', (3000, 3000), os.urandom(3000 * 3000 * 3))   # noisy = big file
        buf = io.BytesIO()
        img.save(buf, format='JPEG', quality=95)
        big = SimpleUploadedFile('id_card.jpg', buf.getvalue(), content_type='image/jpeg')
        small = shrink_image(big)
        self.assertLess(small.size, big.size)
        self.assertEqual(small.name, 'id_card.jpg')
        self.assertLessEqual(max(Image.open(small).size), 2000)
        pdf = SimpleUploadedFile('degree.pdf', b'%PDF-1.4' + b'0' * (2 * 1024 * 1024))
        self.assertIs(shrink_image(pdf), pdf)

    def test_online_storage_used_when_configured(self):
        from apps.documents.models import get_private_storage, PrivateStorage
        self.assertIsInstance(get_private_storage(), PrivateStorage)
        cfg = {'bucket_name': 'workhub', 'endpoint_url': 'https://x.supabase.co/storage/v1/s3', 'access_key': 'a',
               'secret_key': 'b', 'region_name': 'ap-southeast-1', 'default_acl': None, 'querystring_auth': True,
               'file_overwrite': False, 'addressing_style': 'path', 'signature_version': 's3v4'}
        with override_settings(DOCUMENT_S3=cfg):
            st = get_private_storage()
            self.assertEqual(type(st).__name__, 'S3Storage')
            self.assertEqual(st.bucket_name, 'workhub')
