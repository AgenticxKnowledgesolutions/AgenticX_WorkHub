from django.core.management.base import BaseCommand

from apps.notifications.reminders import send_due_meeting_reminders


class Command(BaseCommand):
    help = 'Send reminders for meetings starting soon. For hosting: run every minute (cron / Task Scheduler).'

    def handle(self, *args, **opts):
        n = send_due_meeting_reminders()
        self.stdout.write(f'{n} meeting reminder(s) sent.')
