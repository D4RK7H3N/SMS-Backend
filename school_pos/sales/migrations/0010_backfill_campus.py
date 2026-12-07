from django.db import migrations

from campuses import migration_utils as mu


def apply(apps, schema_editor):
    mu.backfill_campus(apps, 'sales.DailyCashReport')
    mu.backfill_campus(apps, 'sales.Disbursement')
    mu.backfill_campus(apps, 'sales.Sale')
    mu.backfill_campus(apps, 'sales.Terminal')


def undo(apps, schema_editor):
    mu.clear_campus(apps, 'sales.DailyCashReport')
    mu.clear_campus(apps, 'sales.Disbursement')
    mu.clear_campus(apps, 'sales.Sale')
    mu.clear_campus(apps, 'sales.Terminal')


class Migration(migrations.Migration):
    dependencies = [
        ('sales', '0009_dailycashreport_campus_disbursement_campus_and_more'),
        ('campuses', '0002_default_campus'),
    ]

    operations = [migrations.RunPython(apply, undo)]
