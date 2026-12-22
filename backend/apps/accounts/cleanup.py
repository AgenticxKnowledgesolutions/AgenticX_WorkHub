"""Data clean-up for TESTING (owner, 9 Dec 2026: "make a delete option ... so I can test and remove the data").

Admin only. Two tools:
  * delete_person(employee): one person and everything that belongs to them;
  * clear_categories([...]): wipe whole kinds of data (tasks, attendance, ...).

Brought back 17 Dec 2026 (owner: remove test data before real use).
Safety: switched on by default only on this computer (developer mode). On the hosting server it is OFF
unless ALLOW_DATA_CLEANUP=True is set on purpose. Before every clean-up a copy of the SQLite database is
saved two folders above backend/ (same place as the earlier backups).
"""
import shutil
from datetime import datetime

from django.apps import apps
from django.conf import settings
from django.db import transaction

# key -> (label shown on the page, what is removed)
CATEGORIES = {
    'tasks': ('Tasks', 'All tasks with their history and comments.'),
    'attendance': ('Attendance', 'All check-ins, check-outs and corrections.'),
    'leave': ('Leave, WFH & comp-off', 'All leave and work-from-home requests and comp-offs. Leave balances start again from 0 used.'),
    'daily_reports': ('Daily work reports', 'All daily reports and reviews.'),
    'meetings': ('Meetings', 'All meetings and their action points.'),
    'training': ('Batches & classes', 'All batches, their students and scheduled classes. The course list is kept.'),
    'documents': ('Documents', 'All uploaded files (company and employee), including the files on disk.'),
    'payroll': ('Payroll', 'Salaries, monthly pay runs, salary slips, advances and payment details.'),
    'notifications': ('Alerts', 'All bell notifications.'),
    'audit': ('Audit log', 'The whole audit log.'),
    'people': ('People (everyone except Admins)', 'Every employee and login except Admins, with all their records.'),
}

# Models per category, deleted in this order (children first).
MODELS = {
    'tasks': ['tasks.TaskComment', 'tasks.TaskStatusHistory', 'tasks.Task'],
    'attendance': ['attendance.AttendanceRecord'],
    'leave': ['leave.LeaveRequest', 'leave.CompOffCredit', 'leave.WFHRequest'],
    'daily_reports': ['daily_reports.DailyReport'],
    'meetings': ['meetings.MeetingActionItem', 'meetings.Meeting'],
    'training': ['training.Student', 'training.ClassSchedule', 'training.Batch'],
    'documents': ['documents.DocumentFile'],
    'payroll': ['payroll.ArrearsLine', 'payroll.AdvanceRecovery', 'payroll.Payslip', 'payroll.PayrollRun',
                'payroll.SalaryAdvance', 'payroll.Salary', 'payroll.PayProfile'],
    'notifications': ['notifications.Notification'],
    'audit': ['audit.AuditLog'],
}


def enabled():
    return bool(getattr(settings, 'ALLOW_DATA_CLEANUP', False))


def _model(label):
    try:
        return apps.get_model(label)
    except LookupError:
        return None


def counts():
    out = {}
    for key in CATEGORIES:
        if key == 'people':
            Employee = apps.get_model('employees', 'Employee')
            out[key] = Employee.objects.exclude(user__role='admin').count()
            continue
        n = 0
        for label in MODELS[key]:
            m = _model(label)
            if m is not None and not label.endswith(('History', 'Comment', 'ActionItem', 'Line', 'Recovery', 'Student')):
                n += m.objects.count()
        out[key] = n
    return out


def backup_database():
    """Before deleting: on this computer copy the SQLite file; on the server save an encrypted backup
    (same as the nightly one, listed under Audit Log > Backups). Returns the file name or ''."""
    db = settings.DATABASES['default']
    if 'sqlite' not in db['ENGINE']:
        # Own name with the time (17 Dec 2026), so a second clean-up the same day never overwrites the
        # copy made before the first one, and the nightly backup still runs.
        try:
            from django.core.files.base import ContentFile
            from django.utils import timezone
            from .server_jobs import BACKUP_DIR, _storage, make_backup_bytes
            now = timezone.localtime()
            return _storage().save(f'{BACKUP_DIR}/workhub_{now:%Y-%m-%d}_cleanup_{now:%H%M%S}.json.gz.enc',
                                   ContentFile(make_backup_bytes()))
        except Exception:
            return ''
    src = db['NAME']
    name = f'db_backup_{datetime.now():%Y-%m-%d_%H%M%S}_before_cleanup.sqlite3'
    dest = settings.BASE_DIR.parent.parent / name
    shutil.copy2(src, dest)
    return name


def _delete_files(qs):
    for d in qs:
        try:
            d.file.storage.delete(d.file.name)
        except Exception:
            pass


def _quiet():
    """No 'New task'/'Batch assigned' alerts or audit noise while deleting."""
    try:
        from apps.notifications import signals as nsig
        nsig.QUIET = True
    except Exception:
        pass


def _loud():
    try:
        from apps.notifications import signals as nsig
        nsig.QUIET = False
    except Exception:
        pass


def _reset_balances():
    LeaveBalance = _model('leave.LeaveBalance')
    if LeaveBalance is not None:
        LeaveBalance.objects.update(used_days=0)


def clear_categories(keys):
    """Delete every record of the chosen kinds. Returns {key: number of main records removed}."""
    done = {}
    _quiet()
    try:
        with transaction.atomic():
            if 'people' in keys:
                Employee = apps.get_model('employees', 'Employee')
                n = 0
                for emp in Employee.objects.exclude(user__role='admin'):
                    _delete_person_records(emp)
                    n += 1
                done['people'] = n
            # the audit log last, so the deletions above don't leave fresh entries behind
            for key in sorted(keys, key=lambda k: k == 'audit'):
                if key == 'people' or key not in MODELS:
                    continue
                total = 0
                for label in MODELS[key]:
                    m = _model(label)
                    if m is None:
                        continue
                    if label == 'documents.DocumentFile':
                        _delete_files(list(m.objects.all()))
                    total = m.objects.all().delete()[0] or total
                if key == 'daily_reports':
                    # 18 Dec 2026: days before today never count as "missing" for the people kept.
                    from django.utils import timezone
                    AppSetting = _model('attendance.AppSetting')
                    if AppSetting is not None:
                        AppSetting.objects.update_or_create(key='reports_start_date',
                                                            defaults={'value': timezone.localdate().isoformat()})
                        done['reports_from_today'] = True
                if key in ('attendance', 'leave'):
                    # 17 Dec 2026: otherwise the timed job would mark the remaining staff as "no check-in"
                    # Loss of Pay for the cleared days. The Admin sets the real start date again.
                    AppSetting = _model('attendance.AppSetting')
                    if AppSetting is not None and AppSetting.objects.filter(key='lop_start_date').delete()[0]:
                        done['lop_paused'] = True
                if key == 'leave':
                    _reset_balances()
                    # 'On leave' marks in attendance came from those requests
                    AR = _model('attendance.AttendanceRecord')
                    AR.objects.filter(status='LEAVE', check_in_time__isnull=True).delete()
                done[key] = total
    finally:
        _loud()
    return done


def _delete_person_records(emp):
    """Everything that belongs to one employee, then the employee and their login."""
    user = emp.user
    DocumentFile = _model('documents.DocumentFile')
    docs = list(DocumentFile.objects.filter(owner_employee=emp))
    _delete_files(docs)
    DocumentFile.objects.filter(owner_employee=emp).delete()
    Payslip = _model('payroll.Payslip')
    if Payslip is not None:
        Payslip.objects.filter(employee=emp).delete()
    ClassSchedule = _model('training.ClassSchedule')
    ClassSchedule.objects.filter(trainer=emp).delete()          # classes they were the trainer of
    _model('tasks.Task').objects.filter(is_personal=True, created_by=emp).delete()   # their private to-dos
    emp.delete()                                                # attendance, leave, reports, salary... (cascade)
    if user is not None:
        user.delete()                                           # login, alerts


def delete_person(emp):
    _quiet()
    try:
        with transaction.atomic():
            _delete_person_records(emp)
    finally:
        _loud()
