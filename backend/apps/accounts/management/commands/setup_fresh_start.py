"""Prepare an EMPTY WorkHub (new server) for real use (owner, 9 Dec 2026: the local data is test data;
the live server starts empty and the real people are entered there).

    python manage.py setup_fresh_start --admin-name "Real Name" --admin-email real@address

It does, and is safe to run again:
  1. Leave types: Casual Leave (CL) and Compensatory Off (COMP).
  2. The course list (load_website_courses).
  3. Kerala public holidays for this year and next (where the list exists).
  4. The first Admin login (only if no active Admin exists yet). The Admin gets a set-password
     email (when email is set up) and the link is also printed here.
After that: the Admin logs in, adds the Director; the Director adds everyone else.
"""
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.emails import send_login_invite, set_password_link
from apps.accounts.models import User
from apps.audit.recorder import log_event


class Command(BaseCommand):
    help = 'Prepare an empty WorkHub: leave types, courses, holidays and the first Admin login.'

    def add_arguments(self, parser):
        parser.add_argument('--admin-name', required=True)
        parser.add_argument('--admin-email', required=True)
        parser.add_argument('--joining-date', help='YYYY-MM-DD (default: today)')

    def handle(self, admin_name, admin_email, joining_date=None, **opts):
        from apps.employees.models import Employee
        from apps.employees.views import next_employee_id, leave_balances_for, split_name
        from apps.leave.models import LeaveType
        from apps.attendance.public_holidays import load_public_holidays

        email = admin_email.strip().lower()
        name = ' '.join(admin_name.split())
        if '@' not in email or len(name) < 2:
            raise CommandError('Give a real --admin-name and --admin-email.')

        # 1. Leave types
        LeaveType.objects.update_or_create(code='CL', defaults={
            'name': 'Casual Leave', 'max_days_per_year': 12, 'is_active': True,
            'description': '1 per month; unused carries forward, at most 3 at a time; lapses at year end.'})
        LeaveType.objects.get_or_create(code='COMP', defaults={
            'name': 'Compensatory Off', 'max_days_per_year': 0, 'is_active': True,
            'description': 'Earned for working on an off day (granted by Director/Admin). Use in the same month.'})
        self.stdout.write(self.style.SUCCESS('Leave types ready: Casual Leave, Compensatory Off.'))

        # 2. Courses
        call_command('load_website_courses', stdout=self.stdout)

        # 3. Public holidays
        year = timezone.localdate().year
        for y in (year, year + 1):
            added = load_public_holidays(y)
            self.stdout.write(f'Kerala public holidays {y}: {len(added)} added.')

        # 4. First Admin
        if User.objects.filter(role='admin', is_active=True, is_active_employee=True).exists():
            self.stdout.write(self.style.WARNING('An active Admin already exists, so no new Admin was made. '
                                                 'Use emergency_login_link if they cannot log in.'))
            return
        if User.objects.filter(email__iexact=email).exists() or Employee.objects.filter(email__iexact=email).exists():
            raise CommandError(f'{email} is already used by another login.')
        with transaction.atomic():
            first, last = split_name(name)
            user = User(username=email, email=email, role='admin', first_name=first, last_name=last)
            user.set_unusable_password()
            user.save()
            emp = Employee.objects.create(employee_id=next_employee_id(), user=user, full_name=name, email=email,
                                          date_of_joining=joining_date or timezone.localdate())
            leave_balances_for(emp)
        log_event('First Admin created (server command)', 'Accounts', user.pk, email)
        self.stdout.write(self.style.SUCCESS(f'Admin created: {name} ({emp.employee_id}, {email}).'))
        try:
            send_login_invite(user, emp, 'welcome')
            sent = 'smtp' in settings.EMAIL_BACKEND.lower()
            self.stdout.write('Welcome email sent.' if sent else 'Email is not set up: the welcome email was only saved as a file.')
        except Exception as exc:
            self.stdout.write(self.style.WARNING(f'The welcome email could not be sent: {exc}'))
        self.stdout.write('Set-password link (works once, valid 3 days; give it only to the Admin):')
        self.stdout.write(set_password_link(user))
        self.stdout.write('Next: the Admin logs in, edits their own details (phone, emergency contact, working hours) '
                          'and adds the Director on the People page. The Director then adds everyone else.')
