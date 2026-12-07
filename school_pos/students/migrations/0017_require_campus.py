import django.db.models.deletion

from django.db import migrations, models

import campuses.defaults


class Migration(migrations.Migration):
    dependencies = [('students', '0016_backfill_campus')]

    operations = [
        migrations.AlterField(
            model_name='Student',
            name='campus',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, default=campuses.defaults.default_campus_id, related_name='students', to='campuses.campus'),
        ),
    ]
