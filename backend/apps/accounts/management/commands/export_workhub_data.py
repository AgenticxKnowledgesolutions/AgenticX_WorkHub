"""Copy all WorkHub data to one file, to load it into the hosting database (8 Dec 2026).

    python manage.py export_workhub_data                # -> workhub_data.json (in backend/)
    python manage.py export_workhub_data --out D:/x.json

On the hosting server (after `migrate` and `createcachetable`):
    python manage.py import_workhub_data workhub_data.json

The file holds EVERYTHING, including PAN and bank numbers in readable form (they are scrambled again
with the server's key when loaded). Copy it only over a safe channel and delete it after loading.
Logins (tokens), sessions and Django's own tables are left out: everyone simply logs in again.
"""
from django.core.management import call_command
from django.core.management.base import BaseCommand

EXCLUDE = ['contenttypes', 'auth.permission', 'sessions', 'admin.logentry', 'authtoken']


class Command(BaseCommand):
    help = 'Export all WorkHub data to a JSON file for moving to the hosting server.'

    def add_arguments(self, parser):
        parser.add_argument('--out', default='workhub_data.json')

    def handle(self, *args, **opts):
        # Always UTF-8 (Windows would otherwise save some characters in its own code page).
        with open(opts['out'], 'w', encoding='utf-8') as f:
            call_command('dumpdata', exclude=EXCLUDE, natural_foreign=True, indent=1, stdout=f)
        self.stdout.write(self.style.SUCCESS(
            f"Saved to {opts['out']}. It contains private data: copy it safely and delete it after loading."))
