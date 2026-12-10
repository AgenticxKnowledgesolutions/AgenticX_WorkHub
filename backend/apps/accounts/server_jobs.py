"""Timed jobs and nightly backups for hosting (Render free plan, 10 Dec 2026).

run_due_jobs() is called by `manage.py run_jobs` (this computer / a normal server) and by the protected
address POST /api/v1/server/jobs/ (Render: an outside timer calls it every 5 minutes, which also keeps
the free site awake).

Nightly backup: from BACKUP_HOUR (8 PM) once a day, all data is exported (like export_workhub_data),
compressed and ENCRYPTED with the field key (FIELD_ENCRYPTION_KEY), then saved in the private storage
under backups/. The last BACKUP_KEEP_DAYS days are kept. The Admin can download them (Audit Log page).
Restore: `manage.py import_workhub_data <file>.json.gz.enc` on a server with the same key.
"""
import gzip
from datetime import timedelta
import io
import logging

from django.conf import settings
from django.core.management import call_command
from django.utils import timezone

log = logging.getLogger('apps.accounts')

BACKUP_DIR = 'backups'
EXCLUDE = ['contenttypes', 'auth.permission', 'sessions', 'admin.logentry', 'authtoken']


def _storage():
    from apps.documents.models import get_private_storage
    return get_private_storage()


def backup_name(day):
    return f'{BACKUP_DIR}/workhub_{day.isoformat()}.json.gz.enc'


def make_backup_bytes():
    from apps.payroll.crypto import _fernet
    buf = io.StringIO()
    call_command('dumpdata', exclude=EXCLUDE, natural_foreign=True, stdout=buf)
    packed = gzip.compress(buf.getvalue().encode('utf-8'))
    return _fernet().encrypt(packed)


def read_backup_bytes(data):
    """Encrypted backup file contents -> the JSON text (for restoring)."""
    from apps.payroll.crypto import _fernet
    return gzip.decompress(_fernet().decrypt(data)).decode('utf-8')


def list_backups():
    storage = _storage()
    try:
        _dirs, files = storage.listdir(BACKUP_DIR)
    except (FileNotFoundError, OSError):
        return []
    rows = []
    for name in sorted((f for f in files if f.startswith('workhub_') and f.endswith('.json.gz.enc')), reverse=True):
        try:
            size = storage.size(f'{BACKUP_DIR}/{name}')
        except Exception:
            size = None
        rows.append({'name': name, 'date': name[len('workhub_'):len('workhub_') + 10], 'size': size})
    return rows


def run_backup_if_due(now=None, force=False):
    """Make today's backup once, after BACKUP_HOUR. Returns the file name or None."""
    from django.core.files.base import ContentFile
    now = timezone.localtime(now or timezone.now())
    if not force and now.hour < settings.BACKUP_HOUR:
        return None
    storage = _storage()
    name = backup_name(now.date())
    if not force and storage.exists(name):
        return None
    if force and storage.exists(name):
        storage.delete(name)
    saved = storage.save(name, ContentFile(make_backup_bytes()))
    # remove backups older than BACKUP_KEEP_DAYS
    cutoff = (now.date() - timedelta(days=settings.BACKUP_KEEP_DAYS)).isoformat()
    for row in list_backups():
        if row['date'] < cutoff:
            try:
                storage.delete(f"{BACKUP_DIR}/{row['name']}")
            except Exception as exc:
                log.warning('Old backup %s not removed: %s', row['name'], exc)
    log.info('Backup saved: %s', saved)
    return saved


def run_due_jobs(with_backup=True):
    """Everything time-based. Each part runs on its own, so one failure never stops the others."""
    result = {'meeting_reminders': 0, 'no_checkin_marked': 0, 'backup': None, 'errors': []}
    try:
        from apps.notifications.reminders import send_due_meeting_reminders
        result['meeting_reminders'] = send_due_meeting_reminders()
    except Exception as exc:
        result['errors'].append(f'reminders: {exc}')
    try:
        from apps.attendance.no_checkin import mark_no_checkin
        result['no_checkin_marked'] = mark_no_checkin(force=True)   # also flags missed check-outs
    except Exception as exc:
        result['errors'].append(f'no check-in: {exc}')
    if with_backup:
        try:
            result['backup'] = run_backup_if_due()
        except Exception as exc:
            result['errors'].append(f'backup: {exc}')
    for e in result['errors']:
        log.error('Timed job error: %s', e)
    return result
