from django.db import migrations

from campuses import migration_utils as mu


def apply(apps, schema_editor):
    mu.backfill_campus(apps, 'tours.EducationalTour')
    mu.backfill_campus(apps, 'tours.TourEnrollment')
    mu.backfill_campus(apps, 'tours.TourPayment')


def undo(apps, schema_editor):
    mu.clear_campus(apps, 'tours.EducationalTour')
    mu.clear_campus(apps, 'tours.TourEnrollment')
    mu.clear_campus(apps, 'tours.TourPayment')


class Migration(migrations.Migration):
    dependencies = [
        ('tours', '0006_educationaltour_campus_tourenrollment_campus_and_more'),
        ('campuses', '0002_default_campus'),
    ]

    operations = [migrations.RunPython(apply, undo)]
