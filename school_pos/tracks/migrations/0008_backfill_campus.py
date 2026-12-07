from django.db import migrations

from campuses import migration_utils as mu


def apply(apps, schema_editor):
    mu.backfill_course_level(apps)
    mu.backfill_campus(apps, 'tracks.Section')
    mu.backfill_strand_level(apps)


def undo(apps, schema_editor):
    mu.clear_levels(apps)
    mu.clear_campus(apps, 'tracks.Section')


class Migration(migrations.Migration):
    dependencies = [
        ('tracks', '0007_course_level_section_campus_strand_level'),
        ('campuses', '0002_default_campus'),
    ]

    operations = [migrations.RunPython(apply, undo)]
