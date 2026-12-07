"""Read-only campus audit. Never writes to the database.

Reports row counts by (campus, level) for enrollments and by (campus, student
level) for payments, then flags rows that violate the campus's level
permissions or are missing a campus. Use --csv to export the violations.
"""
import csv
import sys
from collections import Counter, defaultdict
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError

from campuses.levels import to_campus_level
from campuses.models import Campus
from campuses.rules import campus_levels
from students.models import Student
from tracks.models import Course, Section, Strand


ENTITY_MODELS = (
    ("Student", Student, lambda o: to_campus_level(o.level_type)),
    ("Section", Section, lambda o: to_campus_level(o.level_type)),
    ("Strand", Strand, lambda o: o.level),
    ("Course", Course, lambda o: o.level),
)

PAYMENT_MODELS = (
    ("Payment", "payments.models", "Payment", "student"),
    ("TuitionPayment", "tuition.models", "TuitionPayment", "student"),
    ("AssessmentPayment", "assessment.models", "AssessmentPayment", "student"),
    ("TourPayment", "tours.models", "TourPayment", "student"),
    ("GraduationPayment", "graduation.models", "GraduationPayment", "student"),
    # DormPayment reaches the student through its assignment.
    ("DormPayment", "dorm.models", "DormPayment", "assignment__student"),
)


class Command(BaseCommand):
    help = "Audit campus placement and payment permissions (read-only)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--csv", dest="csv_path",
            help="Write the violations to this CSV file as well as printing them.",
        )

    def handle(self, *args, **options):
        report = self.run_audit()
        if options.get("csv_path"):
            self.write_csv(report["violations"], options["csv_path"])
            self.stdout.write("CSV written to %s" % options["csv_path"])

        self.stdout.write("CAMPUS AUDIT (read-only)")
        self.stdout.write("=" * 78)
        for title, rows in report["entities"]:
            self.stdout.write(title)
            for (campus, level), count in sorted(rows.items(), key=lambda x: (x[0][0], x[0][1] or "")):
                self.stdout.write("  %-24s %-10s %5d" % (campus, level or "-", count))
        for title, rows in report["payments"]:
            self.stdout.write(title)
            for (campus, level), (count, total) in sorted(rows.items(), key=lambda x: (x[0][0], x[0][1] or "")):
                self.stdout.write("  %-24s %-10s %5d  %12s" %
                                  (campus, level or "-", count, total))
        self.stdout.write("-" * 78)
        if report["violations"]:
            self.stdout.write("VIOLATIONS: %d" % len(report["violations"]))
            for v in report["violations"][:200]:
                self.stdout.write("  %-18s #%-7s %-22s %-10s %s" %
                                  (v["model"], v["id"], v["campus"], v["level"], v["problem"]))
            if len(report["violations"]) > 200:
                self.stdout.write("  ... and %d more" % (len(report["violations"]) - 200))
        else:
            self.stdout.write("VIOLATIONS: 0 — all rows comply.")
        if report["violations"]:
            sys.exit(1)

    def run_audit(self):
        """Return a JSON-safe report. Pure reads — safe to call from tests."""
        from importlib import import_module

        campuses = {c.pk: c for c in Campus.objects.all()}
        enrol_permission = {
            c.pk: campus_levels(c, "enroll") for c in campuses.values()
        }
        collect_permission = {
            c.pk: campus_levels(c, "collect") for c in campuses.values()
        }
        violations = []

        def campus_name(pk):
            return campuses[pk].name if pk in campuses else "MISSING(id=%s)" % pk

        def flag(model, obj_id, campus_pk, level, problem):
            violations.append({
                "model": model, "id": obj_id,
                "campus": campus_name(campus_pk), "level": level or "-",
                "problem": problem,
            })

        entities = []
        for title, model, level_of in ENTITY_MODELS:
            counts = Counter()
            campus_required = not model._meta.get_field("campus").null
            for row in model.objects.all():
                level = level_of(row)
                counts[(campus_name(row.campus_id), level)] += 1
                if row.campus_id is None and campus_required:
                    flag(title, row.id, None, level, "null campus on a required field")
                elif row.campus_id is not None and level and level not in enrol_permission.get(row.campus_id, set()):
                    flag(title, row.id, row.campus_id, level,
                         "campus cannot enroll this level")
            entities.append((title, dict(counts)))

        payments = []
        for title, module_name, model_name, student_path in PAYMENT_MODELS:
            model = getattr(import_module(module_name), model_name)
            counts = defaultdict(lambda: [0, Decimal("0")])
            campus_required = not model._meta.get_field("campus").null
            qs = model.objects.select_related(student_path)
            for row in qs:
                student = row
                for part in student_path.split("__"):
                    student = getattr(student, part, None) if student else None
                level = to_campus_level(getattr(student, "level_type", None))
                campus_pk = row.campus_id
                bucket = counts[(campus_name(campus_pk), level)]
                bucket[0] += 1
                bucket[1] += Decimal(str(row.amount or 0))
                if campus_pk is None and campus_required:
                    flag(title, row.id, None, level, "null campus on a required field")
                elif campus_pk is not None and level and level not in collect_permission.get(campus_pk, set()):
                    flag(title, row.id, campus_pk, level,
                         "campus cannot collect payments for this level")
            payments.append((title, {key: (value[0], value[1]) for key, value in counts.items()}))

        return {"entities": entities, "payments": payments, "violations": violations}

    def write_csv(self, violations, path):
        if not path:
            raise CommandError("No CSV path given.")
        with open(path, "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(
                handle, fieldnames=["model", "id", "campus", "level", "problem"]
            )
            writer.writeheader()
            writer.writerows(violations)
