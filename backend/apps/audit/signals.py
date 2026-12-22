"""Automatic audit entries for create / update / delete of business records.

For each tracked model: which module it belongs to, a readable name, and which fields to ignore.
Updates record only the fields that actually changed, as {field: [before, after]}.
"""
from django.apps import apps
from django.db.models.signals import pre_save, post_save, post_delete

from .recorder import log_event, clean_value

ALWAYS_IGNORE = {'created_at', 'updated_at', 'submitted_at', 'last_login', 'password', 'date_joined'}

# (app_label.Model, module shown in the log, extra fields to ignore)
TRACKED = [
    ('accounts.User', 'Accounts', {'username', 'first_name', 'last_name', 'phone', 'is_staff', 'is_superuser'}),
    ('employees.Employee', 'Employees', set()),
    ('employees.Department', 'Employees', set()),
    ('employees.Designation', 'Employees', set()),
    ('employees.CustomRole', 'Employees', set()),   # added roles (18 Dec 2026)
    ('tasks.Task', 'Tasks', set()),
    ('attendance.AttendanceRecord', 'Attendance', set()),
    ('attendance.OfficeLocation', 'Attendance', set()),
    ('leave.LeaveRequest', 'Leave', set()),
    ('leave.LeaveBalance', 'Leave', set()),
    ('leave.LeaveType', 'Leave', set()),
    ('leave.CompOffCredit', 'Leave', set()),
    ('leave.WFHRequest', 'Leave', set()),
    ('training.Course', 'Training', set()),
    ('training.Batch', 'Training', set()),
    ('training.ClassSchedule', 'Training', set()),
    ('training.Student', 'Training', set()),
    ('daily_reports.DailyReport', 'Daily Reports', set()),
    ('meetings.Meeting', 'Meetings', set()),
    ('meetings.MeetingActionItem', 'Meetings', set()),
    ('documents.DocumentFile', 'Documents', {'stored_name'}),
    ('documents.DocumentCategory', 'Documents', set()),
]

# The User account is created together with its Employee record; only log account changes that matter.
USER_FIELDS_ONLY = {'email', 'role', 'is_active', 'is_active_employee'}


def _label(instance):
    try:
        return str(instance)[:255]
    except Exception:
        return f'{instance.__class__.__name__} #{instance.pk}'


def _snapshot(instance, ignore):
    data = {}
    for f in instance._meta.concrete_fields:
        if f.name in ignore or f.name in ALWAYS_IGNORE:
            continue
        if instance._meta.label == 'accounts.User' and f.name not in USER_FIELDS_ONLY:
            continue
        data[f.name] = clean_value(getattr(instance, f.attname))
    return data


def _connect(model, module, ignore):
    name = model._meta.verbose_name.title()

    def before(sender, instance, raw=False, **kw):
        if raw or not instance.pk:
            instance._audit_before = None
            return
        old = sender.objects.filter(pk=instance.pk).first()
        instance._audit_before = _snapshot(old, ignore) if old else None

    def after(sender, instance, created, raw=False, **kw):
        if raw:
            return
        if getattr(instance, 'is_personal', False):
            # Personal to-dos are private (owner, 21 Dec 2026): only that one exists, no title or details.
            if created:
                log_event('Personal to-do created', module, instance.pk, f'{instance.task_code} (personal)')
            return
        now = _snapshot(instance, ignore)
        if created:
            log_event(f'{name} created', module, instance.pk, _label(instance),
                      changes={k: [None, v] for k, v in now.items() if v not in (None, '', [])})
            return
        before_data = getattr(instance, '_audit_before', None) or {}
        diff = {k: [before_data.get(k), v] for k, v in now.items() if before_data.get(k) != v}
        if diff:
            log_event(f'{name} updated', module, instance.pk, _label(instance), changes=diff)

    def deleted(sender, instance, **kw):
        if getattr(instance, 'is_personal', False):
            log_event('Personal to-do deleted', module, instance.pk, f'{instance.task_code} (personal)')
            return
        log_event(f'{name} deleted', module, instance.pk, _label(instance))

    uid = f'audit_{model._meta.label_lower}'
    pre_save.connect(before, sender=model, weak=False, dispatch_uid=f'{uid}_pre')
    post_save.connect(after, sender=model, weak=False, dispatch_uid=f'{uid}_post')
    post_delete.connect(deleted, sender=model, weak=False, dispatch_uid=f'{uid}_del')


def register():
    for label, module, ignore in TRACKED:
        try:
            model = apps.get_model(label)
        except LookupError:
            continue
        _connect(model, module, ignore)
