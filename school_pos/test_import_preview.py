"""Dry run of the two-step import preview: no data is kept.

Uploads the Grade 12 class list to /bulk_upload/preview/ (a read-only
endpoint) and checks that the header row, sheets, strand titles and problem
badges are understood. Then previews every older USAT file for regressions.
"""

import os
import sys
from pathlib import Path

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "school_pos.settings")
django.setup()

from django.contrib.auth import get_user_model  # noqa: E402
from django.test import override_settings  # noqa: E402
from rest_framework.test import APIClient  # noqa: E402
from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402

HERE = Path(__file__).resolve().parent
USAT = HERE.parent / "USAT"
if not USAT.is_dir():
    USAT = Path(r"C:\Users\DarkZhen\Documents\System Project\USAT")
GRADE12 = USAT / "Grade 12 First Semester S.Y. 2026-2027.xlsx"


def preview(client, path, hosts):
    with open(path, "rb") as handle:
        payload = handle.read()
    upload = SimpleUploadedFile(
        path.name, payload, content_type="application/octet-stream"
    )
    with override_settings(ALLOWED_HOSTS=hosts):
        response = client.post(
            "/api/students/bulk_upload/preview/",
            {"file": upload, "campus": os.getenv("IMPORT_CAMPUS", "AMPARO")}
        )
    body = response.data if hasattr(response, "data") else {}
    return response.status_code, body


def codes(records, code):
    return [r for r in records if any(i["code"] == code for i in r.get("issues", []))]


def main():
    user = get_user_model().objects.filter(is_superuser=True).first()
    if not user:
        print("no superuser")
        return 1
    client = APIClient()
    client.force_authenticate(user=user)
    from django.conf import settings
    hosts = list(settings.ALLOWED_HOSTS) + ["testserver"]

    if not GRADE12.exists():
        print("missing %s" % GRADE12)
        return 1
    status, body = preview(client, GRADE12, hosts)
    print("Grade 12 workbook: status=%s records=%s" %
          (status, (body.get("totals") or {}).get("records")))
    if status != 200 or not body.get("success"):
        print("FAILED: %s" % body.get("error"))
        return 1

    sheets = body.get("sheets") or []
    class_sheets = [s for s in sheets if not s.get("skipped_reason")]
    skipped = [s for s in sheets if s.get("skipped_reason")]
    print("  class sheets=%d skipped=%s" %
          (len(class_sheets), [s["sheet"] for s in skipped]))
    print("  header rows=%s" % [s.get("header_row") for s in class_sheets])

    checks = []
    checks.append(("8 class sheets", len(class_sheets) == 8))
    checks.append(("TOTAL TALLY skipped",
                   any("TALLY" in s["sheet"].upper() for s in skipped)))
    checks.append(("header row 8 everywhere",
                   all(s.get("header_row") == 8 for s in class_sheets)))
    by_sheet = {s["sheet"]: s for s in class_sheets}
    gideon = (by_sheet.get("GIDEON") or {}).get("defaults", {}).get("strand", "")
    hebrews = (by_sheet.get("HEBREWS") or {}).get("defaults", {}).get("strand", "")
    checks.append(("GIDEON -> SMAW (%s)" % gideon, gideon.startswith("Shielded")))
    checks.append(("HEBREWS -> CSS (%s)" % hebrews, hebrews.startswith("Computer Service")))
    records = body.get("records") or []
    years = {r["values"].get("grade_level") for r in records}
    checks.append(("G12 -> Grade 12 (%s)" % years, years == {"Grade 12"}))
    checks.append(("placeholder LRNs flagged",
                   len(codes(records, "missing_lrn")) > 0))
    checks.append(("duplicate name blocks flagged",
                   len(codes(records, "duplicate_block_ignored")) > 0))
    checks.append(("bad DOB flagged",
                   len(codes(records, "bad_dob")) > 0))
    for label, ok in checks:
        print("  %-42s %s" % (label, "OK" if ok else "FAIL"))

    print("=" * 90)
    for path in sorted(USAT.glob("*")):
        if path.suffix.lower() not in (".xlsx", ".xls", ".csv"):
            continue
        code, result = preview(client, path, hosts)
        print("%-52s status=%s records=%s errors=%s" %
              (path.name, code, (result.get("totals") or {}).get("records"),
               result.get("error") or 0))
        if code != 200 or not result.get("success"):
            checks.append(("preview %s" % path.name, False))

    failed = [label for label, ok in checks if not ok]
    print("RESULT: %s" % ("ALL CHECKS PASSED" if not failed else
                          "FAILED: %s" % ", ".join(failed)))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
