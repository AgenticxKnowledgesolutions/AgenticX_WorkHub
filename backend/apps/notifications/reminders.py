"""Automatic meeting reminders (owner, 30 Nov 2026): REMIND_BEFORE_MIN minutes before a meeting,
the organiser and every participant get a notification (which also pops up in the app and, if they
allowed it, as a computer notification).

There is no separate scheduler: this runs whenever anyone's notification bell refreshes (every minute
while WorkHub is open), and from `python manage.py send_meeting_reminders` (for a server cron job).
Each meeting is reminded only once (Meeting.reminder_sent_at); changing its time sends a new one.
"""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from apps.accounts.timefmt import ampm

REMIND_BEFORE_MIN = 10


def send_due_meeting_reminders():
    from apps.meetings.models import Meeting
    from .services import notify

    now = timezone.now()
    due = Meeting.objects.filter(is_cancelled=False, reminder_sent_at__isnull=True,
                                 date_time__gt=now, date_time__lte=now + timedelta(minutes=REMIND_BEFORE_MIN))
    sent = 0
    for m in due:
        with transaction.atomic():
            # Claim the meeting first so two refreshes at the same moment don't both send.
            if not Meeting.objects.filter(pk=m.pk, reminder_sent_at__isnull=True).update(reminder_sent_at=now):
                continue
            people = list(m.participants.select_related('user'))
            if m.organizer_id:
                people.append(m.organizer)
            minutes = max(1, round((m.date_time - now).total_seconds() / 60))
            when = ampm(timezone.localtime(m.date_time))
            where = f' • {m.location_or_link}' if m.location_or_link else ''
            notify(people, f'Meeting in {minutes} min: {m.title}', f'Starts at {when}{where}.',
                   'MEETING', '/meetings', 'WARNING', include_actor=True)
            sent += 1
    return sent
