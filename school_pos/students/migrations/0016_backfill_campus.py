from django.db import migrations

from campuses import migration_utils as mu


def apply(apps, schema_editor):
    mu.backfill_campus(apps, 'students.Student')


def undo(apps, schema_editor):
    mu.clear_campus(apps, 'students.Student')


class Migration(migrations.Migration):
    dependencies = [
        ('students', '0015_student_campus'),
        ('campuses', '0002_default_campus'),
    ]

    operations = [migrations.RunPython(apply, undo)]
