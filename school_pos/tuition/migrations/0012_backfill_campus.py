from django.db import migrations

from campuses import migration_utils as mu


def apply(apps, schema_editor):
    mu.backfill_campus(apps, 'tuition.TuitionPayment')


def undo(apps, schema_editor):
    mu.clear_campus(apps, 'tuition.TuitionPayment')


class Migration(migrations.Migration):
    dependencies = [
        ('tuition', '0011_tuitionpayment_campus'),
        ('campuses', '0002_default_campus'),
    ]

    operations = [migrations.RunPython(apply, undo)]
