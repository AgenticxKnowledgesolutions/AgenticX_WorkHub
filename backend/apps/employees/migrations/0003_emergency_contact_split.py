"""Split the single 'emergency contact' text into a name and a phone number (28 Nov 2026).
Existing text is kept: a phone number found in it goes to the number field, the rest to the name."""
import re

from django.db import migrations, models

PHONE = re.compile(r'\+?\d[\d \-]{8,15}\d')


def split_existing(apps, schema_editor):
    Employee = apps.get_model('employees', 'Employee')
    for emp in Employee.objects.exclude(emergency_contact=''):
        text = emp.emergency_contact.strip()
        m = PHONE.search(text)
        phone = m.group(0).strip() if m else ''
        name = (text.replace(m.group(0), ' ') if m else text).strip(' -,:/|')
        emp.emergency_contact_phone = phone[:25]
        emp.emergency_contact_name = ' '.join(name.split())[:100]
        emp.save(update_fields=['emergency_contact_name', 'emergency_contact_phone'])


def join_back(apps, schema_editor):
    Employee = apps.get_model('employees', 'Employee')
    for emp in Employee.objects.all():
        emp.emergency_contact = ' - '.join(x for x in (emp.emergency_contact_phone, emp.emergency_contact_name) if x)[:100]
        emp.save(update_fields=['emergency_contact'])


class Migration(migrations.Migration):
    dependencies = [('employees', '0002_blood_group')]

    operations = [
        migrations.AddField('employee', 'emergency_contact_name',
                            models.CharField(blank=True, help_text='Name and relationship', max_length=100)),
        migrations.AddField('employee', 'emergency_contact_phone', models.CharField(blank=True, max_length=25)),
        migrations.RunPython(split_existing, join_back),
        migrations.RemoveField('employee', 'emergency_contact'),
    ]
