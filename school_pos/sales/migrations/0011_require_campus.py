import django.db.models.deletion

from django.db import migrations, models

import campuses.defaults


class Migration(migrations.Migration):
    dependencies = [('sales', '0010_backfill_campus')]

    operations = [
        migrations.AlterField(
            model_name='DailyCashReport',
            name='campus',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, default=campuses.defaults.default_campus_id, related_name='daily_cash_reports', to='campuses.campus'),
        ),
        migrations.AlterField(
            model_name='Disbursement',
            name='campus',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, default=campuses.defaults.default_campus_id, related_name='disbursements', to='campuses.campus'),
        ),
        migrations.AlterField(
            model_name='Sale',
            name='campus',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, default=campuses.defaults.default_campus_id, related_name='sales', to='campuses.campus'),
        ),
        migrations.AlterUniqueTogether(
            name='dailycashreport',
            unique_together={('campus', 'prepared_by', 'date')},
        ),
    ]
