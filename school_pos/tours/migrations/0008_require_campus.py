import django.db.models.deletion

from django.db import migrations, models

import campuses.defaults


class Migration(migrations.Migration):
    dependencies = [('tours', '0007_backfill_campus')]

    operations = [
        migrations.AlterField(
            model_name='TourPayment',
            name='campus',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, default=campuses.defaults.default_campus_id, related_name='tour_payments', to='campuses.campus'),
        ),
    ]
