from django.core.management.base import BaseCommand

from apps.attendance.no_checkin import mark_no_checkin


class Command(BaseCommand):
    help = 'Mark Loss of Pay for staff who did not check in (after 5 PM). For hosting: run daily at 17:05.'

    def handle(self, *args, **opts):
        n = mark_no_checkin(force=True)
        self.stdout.write(f'{n} day(s) marked as Loss of Pay for no check-in.')
