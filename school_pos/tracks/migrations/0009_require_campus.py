import django.db.models.deletion

from django.db import migrations, models

import campuses.defaults


class Migration(migrations.Migration):
    dependencies = [('tracks', '0008_backfill_campus')]

    operations = [
        migrations.AlterField(
            model_name='Section',
            name='campus',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, default=campuses.defaults.default_campus_id, related_name='sections', to='campuses.campus'),
        ),
        migrations.AlterField(
            model_name='course',
            name='level',
            field=models.CharField(choices=[('COLLEGE', 'College'), ('TESDA', 'TESDA / Bundled'), ('SHS', 'Senior High School')], default='TESDA', max_length=10),
        ),
        migrations.AlterField(
            model_name='strand',
            name='level',
            field=models.CharField(choices=[('COLLEGE', 'College'), ('TESDA', 'TESDA / Bundled'), ('SHS', 'Senior High School')], default='SHS', max_length=10),
        ),
        migrations.AlterUniqueTogether(
            name='section',
            unique_together={('campus', 'name', 'level_type', 'grade_year')},
        ),
    ]
