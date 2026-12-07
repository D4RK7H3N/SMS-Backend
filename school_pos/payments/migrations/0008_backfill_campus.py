from django.db import migrations

from campuses import migration_utils as mu


def apply(apps, schema_editor):
    mu.backfill_campus(apps, 'payments.Payment')
    mu.backfill_campus(apps, 'payments.StudentCharge')


def undo(apps, schema_editor):
    mu.clear_campus(apps, 'payments.Payment')
    mu.clear_campus(apps, 'payments.StudentCharge')


class Migration(migrations.Migration):
    dependencies = [
        ('payments', '0007_payment_campus_studentcharge_campus'),
        ('campuses', '0002_default_campus'),
    ]

    operations = [migrations.RunPython(apply, undo)]
