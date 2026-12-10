"""Load a file made by `export_workhub_data` into an EMPTY hosting database (8 Dec 2026).

    python manage.py migrate
    python manage.py createcachetable
    python manage.py import_workhub_data workhub_data.json
    python manage.py import_workhub_data workhub_2027-01-05.json.gz.enc   # a nightly backup (same key)

It empties the database first (also the rows the setup itself created), then loads the file without
sending any notifications. Afterwards delete the data file: it holds private data.
"""
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = 'Load an export_workhub_data file into an empty database (no notifications sent).'

    def add_arguments(self, parser):
        parser.add_argument('file')
        parser.add_argument('--yes', action='store_true', help='Do not ask before emptying the database.')

    def handle(self, *args, **opts):
        from apps.employees.models import Employee
        if Employee.objects.exists() and not opts['yes']:
            answer = input('This database already has employees. Empty it and load the file? Type YES: ')
            if answer.strip() != 'YES':
                raise CommandError('Stopped. Nothing was changed.')
        import os
        import tempfile
        path, temp = opts['file'], None
        if path.endswith('.enc'):
            # a nightly backup (10 Dec 2026): compressed + encrypted with FIELD_ENCRYPTION_KEY
            from apps.accounts.server_jobs import read_backup_bytes
            with open(path, 'rb') as f:
                text = read_backup_bytes(f.read())
            fd, temp = tempfile.mkstemp(suffix='.json')
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                f.write(text)
            path = temp
        from apps.notifications import signals
        signals.QUIET = True
        try:
            call_command('flush', interactive=False)
            call_command('loaddata', path)
        finally:
            signals.QUIET = False
            if temp:
                os.remove(temp)
        self.stdout.write(self.style.SUCCESS('Loaded. Now delete the data file (it contains private data).'))
