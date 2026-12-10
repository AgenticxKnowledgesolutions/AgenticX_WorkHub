from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('leave', '0006_half_day'),
    ]

    operations = [
        migrations.AddField(
            model_name='leaverequest',
            name='comp_dates',
            field=models.JSONField(blank=True, default=list),
        ),
    ]
