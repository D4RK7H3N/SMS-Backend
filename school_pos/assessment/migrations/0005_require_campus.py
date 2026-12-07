import django.db.models.deletion

from django.db import migrations, models

import campuses.defaults


class Migration(migrations.Migration):
    dependencies = [('assessment', '0004_backfill_campus')]

    operations = [
        migrations.AlterField(
            model_name='AssessmentPayment',
            name='campus',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, default=campuses.defaults.default_campus_id, related_name='assessment_payments', to='campuses.campus'),
        ),
    ]
