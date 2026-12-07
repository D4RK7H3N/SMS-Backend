import django.db.models.deletion

from django.db import migrations, models

import campuses.defaults


class Migration(migrations.Migration):
    dependencies = [('dorm', '0004_backfill_campus')]

    operations = [
        migrations.AlterField(
            model_name='DormPayment',
            name='campus',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, default=campuses.defaults.default_campus_id, related_name='dorm_payments', to='campuses.campus'),
        ),
    ]
