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
                from django.conf import settings
                from apps.accounts.server_jobs import run_due_jobs
                # nightly backup only when files live in online storage (hosting), not on this computer
                res = run_due_jobs(with_backup=bool(settings.DOCUMENT_S3))
                r, n = res['meeting_reminders'], res['no_checkin_marked']
                if r or n or res['backup'] or not opts['loop']:
                    self.stdout.write(f"{r} meeting reminder(s), {n} no-check-in day(s) marked"
                                      f"{', backup ' + res['backup'] if res['backup'] else ''}.")
            except Exception as e:  # keep looping
                self.stderr.write(f'Job error: {e}')
            if not opts['loop']:
                break
            time.sleep(60)
