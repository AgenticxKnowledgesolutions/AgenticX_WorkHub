"""Creates notifications automatically when important things happen.

Who is told what (owner request, 27 Nov 2026 - "notifications for all important things"):
  Tasks      - assignee: new task, approved, rework needed, cancelled, due date changed
               creator + Director: task submitted for review
  Leave      - Director + Admin: new leave request, leave withdrawn
               employee: approved / rejected
  Classes    - trainer: class scheduled (by hand), changed, cancelled; substitute: asked to take a class
               trainer: assigned to a batch
  Meetings   - participants: invited, rescheduled, cancelled; assignee: action item
  Reports    - employee: Director reviewed the daily report
  Documents  - employee: a document added to their file; Director: employee uploaded a document;
               everyone allowed to see it: new company document
  Attendance - employee: their attendance record was corrected
The person who does the action is never notified about it themselves.
"""
from django.db.models.signals import pre_save, post_save, m2m_changed

from .services import notify, leaders, user_of, CLASSES_LINK
from apps.accounts.timefmt import ampm


def _d(day):
    """Date as '27 Nov 2026' (accepts a date or 'YYYY-MM-DD' text)."""
    if not day:
        return ''
    if isinstance(day, str):
        from django.utils.dateparse import parse_date
        day = parse_date(day[:10]) or day
    return day.strftime('%d %b %Y') if hasattr(day, 'strftime') else str(day)


def _t(value):
    """Time as '14:00' (accepts a time or '14:00:00' text)."""
    if hasattr(value, 'strftime'):
        return ampm(value)
    return str(value or '')[:5]


def _remember_old(sender, instance, raw=False, **kw):
    """Keep the previous saved values so post_save can see what changed."""
    if raw or not instance.pk:
        instance._notify_old = None
        return
    instance._notify_old = sender.objects.filter(pk=instance.pk).values().first()


def _changed(instance, field):
    old = getattr(instance, '_notify_old', None)
    if not old:
        return False
    key = field if field in old else f'{field}_id'
    new = getattr(instance, key, None)
    return old.get(key) != new


def _old(instance, field):
    old = getattr(instance, '_notify_old', None) or {}
    return old.get(field, old.get(f'{field}_id'))


# ---------------- Tasks ----------------
def task_saved(sender, instance, created, raw=False, **kw):
    if raw or created:
        return  # new tasks: assignees are told when they are added (task_assignees_changed)
    t = instance
    name = f'{t.task_code} {t.title}'
    assignees = list(t.assignees.select_related('user'))
    if _changed(t, 'status'):
        if t.status == 'SUBMITTED_FOR_REVIEW':
            who = ', '.join(a.full_name for a in assignees) or 'An assignee'
            giver = user_of(t.created_by)
            reviewers = [giver, *leaders()]
            # Owner, 21 Dec 2026: the Director's own task is reviewed by the Admin.
            if giver and giver.role == 'director' and any(a.id == t.created_by_id for a in assignees):
                reviewers = leaders('admin')
            notify(reviewers, f'Task submitted for review: {t.task_code}',
                   f'{who} submitted "{t.title}" for your review.', 'TASK', '/tasks')
        elif t.status == 'COMPLETED':
            notify(assignees, f'Task approved: {t.task_code}', f'"{t.title}" was approved and closed.', 'TASK', '/tasks', 'SUCCESS')
        elif t.status == 'REWORK_REQUIRED':
            notify(assignees, f'Rework needed: {t.task_code}', f'"{t.title}" was sent back for changes. Open the task to see the feedback.', 'TASK', '/tasks', 'WARNING')
        elif t.status == 'CANCELLED':
            notify(assignees, f'Task cancelled: {t.task_code}', f'"{t.title}" was cancelled. No more work is needed.', 'TASK', '/tasks')
    elif _changed(t, 'due_date') and t.status not in ('COMPLETED', 'CANCELLED'):
        notify(assignees, f'Due date changed: {t.task_code}', f'{name} is now due on {_d(t.due_date)}.', 'TASK', '/tasks', 'WARNING')


def task_assignees_changed(sender, instance, action, pk_set, reverse=False, **kw):
    if action != 'post_add' or reverse or not pk_set:
        return
    from apps.employees.models import Employee
    t = instance
    if t.status in ('COMPLETED', 'CANCELLED'):
        return
    people = Employee.objects.filter(pk__in=pk_set).select_related('user')
    by = t.created_by.full_name if t.created_by else 'the Director'
    notify(people, f'New task: {t.task_code} {t.title}',
           f'Assigned by {by}. Priority {t.get_priority_display()}, due {_d(t.due_date)}.', 'TASK', '/tasks',
           'WARNING' if t.priority == 'HIGH' else 'INFO')


# ---------------- Leave ----------------
def leave_saved(sender, instance, created, raw=False, **kw):
    if raw:
        return
    lv = instance
    from apps.leave.rules import days_text
    days = days_text(lv.start_date, lv.end_date, lv.revoked_dates)   # 23 Dec 2026: no holidays in the text
    kind = lv.leave_type.name if lv.leave_type_id else 'Leave'
    if created and lv.status == 'PENDING':
        extra = f' {lv.affected_classes_count} class(es) are affected.' if lv.affected_classes_count else ''
        w = 0.5 if lv.half_day else 1
        lop, comp = len(lv.lop_dates or []) * w, len(getattr(lv, 'comp_dates', None) or []) * w
        lop_txt = (f' Includes {comp:g} day(s) comp-off.' if comp else '') + (f' Includes {lop:g} day(s) Loss of Pay.' if lop else '')
        # Owner, 9 Dec 2026: the Director's leave goes to the Admin only.
        boss = ('admin',) if lv.employee.user_id and lv.employee.user.role == 'director' else ('director', 'admin')
        notify(leaders(*boss), f'Leave request: {lv.employee.full_name}',
               f'{kind}, {days} ({lv.total_days} day(s)).{lop_txt}{extra}', 'LEAVE', '/leave', 'WARNING')
        return
    if not _changed(lv, 'status'):
        return
    if lv.status == 'APPROVED':
        notify([lv.employee], 'Leave approved', f'Your {kind} for {days} was approved.'
               + (f' Note: {lv.review_remarks}' if lv.review_remarks else ''), 'LEAVE', '/leave', 'SUCCESS')
    elif lv.status == 'REJECTED':
        notify([lv.employee], 'Leave not approved', f'Your {kind} for {days} was rejected.'
               + (f' Reason: {lv.review_remarks}' if lv.review_remarks else ''), 'LEAVE', '/leave', 'WARNING')
    elif lv.status == 'CANCELLED':
        notify(leaders('director', 'admin'), f'Leave withdrawn: {lv.employee.full_name}',
               f'{kind} for {days} was cancelled.', 'LEAVE', '/leave')


# ---------------- Classes & batches ----------------
def class_saved(sender, instance, created, raw=False, **kw):
    if raw:
        return
    c = instance
    when = f'{_d(c.scheduled_date)}, {_t(c.start_time)}-{_t(c.end_time)}'
    where = c.classroom or c.batch.venue
    place = f' • {where}' if where else ''
    label = f'{c.batch.name}: {c.topic}'
    if created:
        if not c.auto_generated:  # "Generate Classes" makes many at once; the batch assignment covers those
            notify([c.trainer], f'New class scheduled: {c.batch.name}', f'{c.topic} on {when}{place}.', 'CLASS', CLASSES_LINK)
        return
    people = [c.trainer, c.substitute_trainer]
    if _changed(c, 'status') and c.status == 'CANCELLED':
        notify(people, f'Class cancelled: {c.batch.name}', f'{c.topic} on {when} was cancelled.'
               + (f' {c.completion_notes}' if c.completion_notes else ''), 'CLASS', CLASSES_LINK, 'WARNING')
        return
    if _changed(c, 'substitute_trainer') and c.substitute_trainer_id:
        notify([c.substitute_trainer], f'Please take a class: {c.batch.name}',
               f'You are the substitute for {c.trainer.full_name}: {c.topic} on {when}{place}.'
               + (f' Reason: {c.substitution_reason}' if c.substitution_reason else ''), 'CLASS', CLASSES_LINK, 'WARNING')
        notify([c.trainer], f'Substitute assigned: {c.batch.name}',
               f'{c.substitute_trainer.full_name} will take your class {c.topic} on {when}.', 'CLASS', CLASSES_LINK)
        return
    if _changed(c, 'trainer'):
        from apps.employees.models import Employee
        old = Employee.objects.filter(pk=_old(c, 'trainer')).select_related('user').first()
        notify([c.trainer], f'Class assigned to you: {c.batch.name}', f'{c.topic} on {when}{place}.', 'CLASS', CLASSES_LINK)
        notify([old], f'Class moved to another trainer: {c.batch.name}', f'{c.topic} on {when} is now with {c.trainer.full_name}.', 'CLASS', CLASSES_LINK)
        return
    if any(_changed(c, f) for f in ('scheduled_date', 'start_time', 'end_time', 'classroom', 'topic')) and c.status != 'COMPLETED':
        notify(people, f'Class changed: {c.batch.name}', f'Now: {label} on {when}{place}.', 'CLASS', CLASSES_LINK, 'WARNING')


def batch_trainers_changed(sender, instance, action, pk_set, reverse=False, **kw):
    if action != 'post_add' or reverse or not pk_set:
        return
    from apps.employees.models import Employee
    b = instance
    if b.status in ('COMPLETED', 'CANCELLED'):
        return  # adding trainers to past trainings (history) is not news
    notify(Employee.objects.filter(pk__in=pk_set).select_related('user'), f'Batch assigned to you: {b.name}',
           f'{b.course.title} ({b.batch_id}), {_d(b.start_date)} to {_d(b.end_date)}'
           + (f', {b.class_timing}' if b.class_timing else '') + '.', 'CLASS', CLASSES_LINK)


# ---------------- Meetings ----------------
def _meeting_when(m):
    from django.utils import timezone
    return f"{timezone.localtime(m.date_time):%d %b %Y}, {ampm(timezone.localtime(m.date_time))}"


def meeting_saved(sender, instance, created, raw=False, **kw):
    if raw or created:
        return  # invitations go out when participants are added
    m = instance
    people = list(m.participants.select_related('user'))
    if _changed(m, 'is_cancelled') and m.is_cancelled:
        notify(people, f'Meeting cancelled: {m.title}', f'The meeting on {_meeting_when(m)} was cancelled.'
               + (f' Reason: {m.cancel_reason}' if m.cancel_reason else ''), 'MEETING', '/meetings', 'WARNING')
    if _changed(m, 'date_time') and m.reminder_sent_at:
        type(m).objects.filter(pk=m.pk).update(reminder_sent_at=None)  # new time -> remind again
    if _changed(m, 'is_cancelled') and m.is_cancelled:
        pass
    elif not m.is_cancelled and (_changed(m, 'date_time') or _changed(m, 'location_or_link')):
        notify(people, f'Meeting changed: {m.title}', f'Now on {_meeting_when(m)}'
               + (f' at {m.location_or_link}' if m.location_or_link else '') + '.', 'MEETING', '/meetings', 'WARNING')


def meeting_participants_changed(sender, instance, action, pk_set, reverse=False, **kw):
    if action != 'post_add' or reverse or not pk_set or instance.is_cancelled:
        return
    from apps.employees.models import Employee
    m = instance
    notify(Employee.objects.filter(pk__in=pk_set).select_related('user'), f'Meeting invite: {m.title}',
           f'{_meeting_when(m)}' + (f' at {m.location_or_link}' if m.location_or_link else '')
           + (f'. Organised by {m.organizer.full_name}' if m.organizer else '') + '.', 'MEETING', '/meetings')


def action_item_saved(sender, instance, created, raw=False, **kw):
    if raw or not created:
        return
    a = instance
    notify([a.assignee], f'Action item from "{a.meeting.title}"', f'{a.description[:150]} (due {_d(a.due_date)}).', 'MEETING', '/meetings')


# ---------------- Daily reports ----------------
def report_saved(sender, instance, created, raw=False, **kw):
    if raw:
        return
    r = instance
    if created:
        # Owner, 10 Dec 2026: the Director's daily report goes to the Admin.
        if r.employee.user_id and r.employee.user.role == 'director':
            notify(leaders('admin'), f"Director's daily report ({_d(r.report_date)})",
                   f"{r.employee.full_name} submitted the report for {_d(r.report_date)}. Open it to review.", 'REPORT', '/daily-reports', 'INFO')
        return
    if r.reviewed_at and _changed(r, 'reviewed_at'):
        notify([r.employee], f'Daily report reviewed ({_d(r.report_date)})',
               r.review_comment or 'Your report was reviewed.', 'REPORT', '/daily-reports', 'SUCCESS')


# ---------------- Documents ----------------
DOC_ROLES = {
    'ALL': None,
    'TRAINER': ('trainer', 'manager', 'director', 'admin'),
    'MANAGEMENT': ('manager', 'director', 'admin'),
    'ADMIN': ('director', 'admin'),
}


def document_saved(sender, instance, created, raw=False, **kw):
    if raw or not created or instance.is_archived:
        return
    from apps.accounts.models import User
    d = instance
    if d.kind == 'EMPLOYEE' and d.owner_employee_id:
        owner = d.owner_employee
        if d.uploaded_by_id and d.uploaded_by_id == getattr(user_of(owner), 'pk', None):
            notify(leaders(), f'New document from {owner.full_name}', f'{d.title}' + (f' ({d.get_doc_type_display()})' if d.doc_type else '') + '.', 'DOCUMENT', '/documents')
        else:
            notify([owner], 'A document was added to your file', f'{d.title}' + (f' ({d.get_doc_type_display()})' if d.doc_type else '') + '.', 'DOCUMENT', '/documents')
    elif d.kind == 'COMPANY':
        roles = DOC_ROLES.get(d.access_role)
        users = User.objects.filter(is_active=True)
        if roles:
            users = users.filter(role__in=roles)
        notify(list(users), f'New company document: {d.title}', d.description[:200] or 'Open Documents to view it.', 'DOCUMENT', '/documents')


# ---------------- Attendance ----------------
def attendance_saved(sender, instance, created, raw=False, **kw):
    if raw or created:
        return
    a = instance
    if a.corrected_by_id and _changed(a, 'correction_notes'):
        notify([a.employee], f'Attendance corrected ({_d(a.date)})',
               'Your attendance record was updated by the office. Open My Attendance to see the details.', 'ATTENDANCE', '/attendance')


# True while `import_workhub_data` loads a data file: loading old records must not send alerts again.
QUIET = False


def _safe(handler):
    """A notification problem must never stop the real save (approving leave, scheduling a class ...)."""
    import functools
    import logging

    @functools.wraps(handler)
    def wrapper(*args, **kwargs):
        if QUIET:
            return
        try:
            handler(*args, **kwargs)
        except Exception:
            logging.getLogger(__name__).exception('Notification handler %s failed', handler.__name__)
    return wrapper


def register():
    from django.apps import apps
    pairs = [
        ('tasks.Task', task_saved), ('leave.LeaveRequest', leave_saved), ('training.ClassSchedule', class_saved),
        ('meetings.Meeting', meeting_saved), ('meetings.MeetingActionItem', action_item_saved),
        ('daily_reports.DailyReport', report_saved), ('documents.DocumentFile', document_saved),
        ('attendance.AttendanceRecord', attendance_saved),
    ]
    for label, handler in pairs:
        model = apps.get_model(label)
        pre_save.connect(_safe(_remember_old), sender=model, dispatch_uid=f'notify-old-{label}', weak=False)
        post_save.connect(_safe(handler), sender=model, dispatch_uid=f'notify-{label}', weak=False)
    Task = apps.get_model('tasks.Task')
    Batch = apps.get_model('training.Batch')
    Meeting = apps.get_model('meetings.Meeting')
    m2m_changed.connect(_safe(task_assignees_changed), sender=Task.assignees.through, dispatch_uid='notify-task-assignees', weak=False)
    m2m_changed.connect(_safe(batch_trainers_changed), sender=Batch.assigned_trainers.through, dispatch_uid='notify-batch-trainers', weak=False)
    m2m_changed.connect(_safe(meeting_participants_changed), sender=Meeting.participants.through, dispatch_uid='notify-meeting-people', weak=False)
