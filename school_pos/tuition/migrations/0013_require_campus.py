import django.db.models.deletion

from django.db import migrations, models

import campuses.defaults


class Migration(migrations.Migration):
    dependencies = [('tuition', '0012_backfill_campus')]

    operations = [
        migrations.AlterField(
            model_name='TuitionPayment',
            name='campus',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, default=campuses.defaults.default_campus_id, related_name='tuition_payments', to='campuses.campus'),
        ),
    ]
