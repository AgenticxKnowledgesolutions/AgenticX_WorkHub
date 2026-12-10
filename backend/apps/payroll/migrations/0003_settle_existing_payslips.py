from django.db import migrations


def settle(apps, schema_editor):
    """Payslips finalised before arrears existed: mark them settled for the unpaid days they already used,
    so the arrears check does not cut those days a second time."""
    Payslip = apps.get_model('payroll', 'Payslip')
    for p in Payslip.objects.filter(run__status='FINALIZED'):
        p.lop_settled = min(30, p.lop_days + p.not_joined_days + p.after_leaving_days)
        p.save(update_fields=['lop_settled'])


class Migration(migrations.Migration):
    dependencies = [('payroll', '0002_payslip_after_leaving_days_payslip_arrears_amount_and_more')]
    operations = [migrations.RunPython(settle, migrations.RunPython.noop)]
