from django.db import migrations

from campuses import migration_utils as mu


def apply(apps, schema_editor):
    mu.backfill_campus(apps, 'dorm.DormAssignment')
    mu.backfill_campus(apps, 'dorm.DormBuilding')
    mu.backfill_campus(apps, 'dorm.DormPayment')
    mu.backfill_campus(apps, 'dorm.DormRoom')


def undo(apps, schema_editor):
    mu.clear_campus(apps, 'dorm.DormAssignment')
    mu.clear_campus(apps, 'dorm.DormBuilding')
    mu.clear_campus(apps, 'dorm.DormPayment')
    mu.clear_campus(apps, 'dorm.DormRoom')


class Migration(migrations.Migration):
    dependencies = [
        ('dorm', '0003_dormassignment_campus_dormbuilding_campus_and_more'),
        ('campuses', '0002_default_campus'),
    ]

    operations = [migrations.RunPython(apply, undo)]
