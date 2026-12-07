from django.db import migrations

from campuses import migration_utils as mu


def apply(apps, schema_editor):
    mu.backfill_campus(apps, 'assessment.AssessmentPayment')
    mu.backfill_campus(apps, 'assessment.StudentAssessment')


def undo(apps, schema_editor):
    mu.clear_campus(apps, 'assessment.AssessmentPayment')
    mu.clear_campus(apps, 'assessment.StudentAssessment')


class Migration(migrations.Migration):
    dependencies = [
        ('assessment', '0003_assessmentpayment_campus_studentassessment_campus'),
        ('campuses', '0002_default_campus'),
    ]

    operations = [migrations.RunPython(apply, undo)]
