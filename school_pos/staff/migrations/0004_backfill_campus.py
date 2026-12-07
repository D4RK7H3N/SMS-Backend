from django.db import migrations

from campuses import migration_utils as mu


def apply(apps, schema_editor):
    mu.backfill_staff(apps)


def undo(apps, schema_editor):
    mu.clear_staff(apps)


class Migration(migrations.Migration):
    dependencies = [
        ('staff', '0003_staffprofile_all_campuses_staffprofile_campuses'),
        ('campuses', '0002_default_campus'),
    ]

    operations = [migrations.RunPython(apply, undo)]
