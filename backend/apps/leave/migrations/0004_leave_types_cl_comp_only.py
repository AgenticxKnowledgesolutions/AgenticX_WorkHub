"""Owner, 1 Dec 2026: only Casual Leave (12 a year, monthly) and Compensatory Off can be applied for.
Sick Leave / Earned Leave are switched off (old records are kept)."""
from django.db import migrations


def forwards(apps, schema_editor):
    LeaveType = apps.get_model('leave', 'LeaveType')
    LeaveType.objects.exclude(code__in=['CL', 'COMP']).update(is_active=False)
    LeaveType.objects.filter(code='CL').update(is_active=True, max_days_per_year=12, name='Casual Leave',
                                               description='1 per month; unused carries forward, at most 3 at a time; lapses at year end.')
    LeaveType.objects.get_or_create(code='COMP', defaults={
        'name': 'Compensatory Off', 'max_days_per_year': 0, 'is_active': True,
        'description': 'Earned for working on an off day (granted by Director/Admin). Use in the same month.',
    })


def backwards(apps, schema_editor):
    LeaveType = apps.get_model('leave', 'LeaveType')
    LeaveType.objects.update(is_active=True)


class Migration(migrations.Migration):
    dependencies = [('leave', '0003_comp_off_wfh')]
    operations = [migrations.RunPython(forwards, backwards)]
