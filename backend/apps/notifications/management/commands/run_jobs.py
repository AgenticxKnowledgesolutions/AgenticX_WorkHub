import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections


class Command(BaseCommand):
    help = ('Timed jobs: meeting reminders (10 min before), no check-in -> Loss of Pay (after 5 PM) and '
            'missed check-outs. Run once (cron every minute when hosted) or with --loop (run_workhub.bat).')

    def add_arguments(self, parser):
        parser.add_argument('--loop', action='store_true', help='Keep running, once a minute.')

    def handle(self, *args, **opts):
        while True:
            close_old_connections()
            try:
                from apps.notifications.reminders import send_due_meeting_reminders
                from apps.attendance.no_checkin import mark_no_checkin
                r = send_due_meeting_reminders()
                n = mark_no_checkin(force=True)
                if r or n or not opts['loop']:
                    self.stdout.write(f'{r} meeting reminder(s), {n} no-check-in day(s) marked.')
            except Exception as e:  # keep looping
                self.stderr.write(f'Job error: {e}')
            if not opts['loop']:
                break
            time.sleep(60)
