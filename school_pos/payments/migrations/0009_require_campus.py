import django.db.models.deletion

from django.db import migrations, models

import campuses.defaults


class Migration(migrations.Migration):
    dependencies = [('payments', '0008_backfill_campus')]

    operations = [
        migrations.AlterField(
            model_name='Payment',
            name='campus',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, default=campuses.defaults.default_campus_id, related_name='payments', to='campuses.campus'),
        ),
    ]
