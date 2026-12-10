"""Send one test email to check the email settings (9 Dec 2026).

    python manage.py send_test_email someone@example.com
"""
from django.conf import settings
from apps.accounts.emails import real_email_on, send_test
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = 'Send a test email to check that WorkHub can send real email.'

    def add_arguments(self, parser):
        parser.add_argument('to')

    def handle(self, to, **opts):
        backend = settings.EMAIL_BACKEND
        if not real_email_on():
            raise CommandError('Real email is not switched on (no backend/email.env found, or EMAIL_BACKEND is not smtp). '
                               'Emails are still only saved as files in backend/sent_emails/.')
        if not settings.EMAIL_HOST_USER or not settings.EMAIL_HOST_PASSWORD:
            raise CommandError('EMAIL_HOST_USER or EMAIL_HOST_PASSWORD is empty in backend/email.env.')
        self.stdout.write(f'Sending through {settings.EMAIL_HOST}:{settings.EMAIL_PORT} as {settings.EMAIL_HOST_USER} ...')
        try:
            send_test(to)
        except Exception as exc:
            hint = ''
            if 'Username and Password not accepted' in str(exc) or '535' in str(exc):
                hint = ('\nGmail refused the login. Use an APP password (16 letters, no spaces) made at '
                        'myaccount.google.com/apppasswords, with 2-Step Verification turned on.')
            raise CommandError(f'Sending failed: {exc}{hint}')
        self.stdout.write(self.style.SUCCESS(f'Sent to {to}. Check that inbox (and the spam folder).'))
        if '127.0.0.1' in settings.SITE_URL or 'localhost' in settings.SITE_URL:
            self.stdout.write(self.style.WARNING(f'Note: links in emails point to {settings.SITE_URL} (this computer). '
                                                 'On the server set SITE_URL to the real address, e.g. https://workhub.agenticx.co.in'))
