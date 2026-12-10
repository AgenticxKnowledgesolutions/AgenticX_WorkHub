from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.attendance.public_holidays import KERALA_PUBLIC_HOLIDAYS, load_public_holidays


class Command(BaseCommand):
    help = 'Add the Kerala public holidays (this year and next by default) that are not in WorkHub yet.'

    def add_arguments(self, parser):
        parser.add_argument('years', nargs='*', type=int)

    def handle(self, *args, **opts):
        this = timezone.localdate().year
        for year in opts['years'] or [this, this + 1]:
            if year not in KERALA_PUBLIC_HOLIDAYS:
                self.stdout.write(f'{year}: no public holiday list in WorkHub yet.')
                continue
            added = load_public_holidays(year)
            self.stdout.write(f'{year}: {len(added)} holiday(s) added.')
