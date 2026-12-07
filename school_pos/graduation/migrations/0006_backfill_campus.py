from django.db import migrations

from campuses import migration_utils as mu


def apply(apps, schema_editor):
    mu.backfill_campus(apps, 'graduation.GraduationEvent')
    mu.backfill_campus(apps, 'graduation.GraduationPayment')
    mu.backfill_campus(apps, 'graduation.StudentGraduation')


def undo(apps, schema_editor):
    mu.clear_campus(apps, 'graduation.GraduationEvent')
    mu.clear_campus(apps, 'graduation.GraduationPayment')
    mu.clear_campus(apps, 'graduation.StudentGraduation')


class Migration(migrations.Migration):
    dependencies = [
        ('graduation', '0005_graduationevent_campus_graduationpayment_campus_and_more'),
        ('campuses', '0002_default_campus'),
    ]

    operations = [migrations.RunPython(apply, undo)]
