"""Apply a campus layout from a JSON data file.

No campus name, code or address is hardcoded here: the command is generic and
idempotent. Run with --dry-run first to see exactly what it would change.
"""
import json

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from campuses.levels import to_legacy_level
from campuses.models import Campus, CampusLevel
from school_config.models import SchoolConfiguration
from students.models import Student
from tracks.models import Section, Strand

VALID_LEVELS = {"COLLEGE", "TESDA", "SHS"}


class Command(BaseCommand):
    help = "Configure campuses, level permissions and record placement from JSON."

    def add_arguments(self, parser):
        parser.add_argument("--config", required=True,
                            help="Path to the campus layout JSON file.")
        parser.add_argument("--dry-run", action="store_true",
                            help="Print the planned changes without saving them.")

    def _load(self, path):
        try:
            with open(path, encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError) as exc:
            raise CommandError("Could not read config %s: %s" % (path, exc))
        if not isinstance(data, dict) or not isinstance(data.get("campuses"), list):
            raise CommandError("Config must contain a 'campuses' list.")
        codes = set()
        for entry in data["campuses"]:
            if not isinstance(entry, dict) or not entry.get("code") or not entry.get("name"):
                raise CommandError("Each campus needs a 'code' and a 'name'.")
            code = str(entry["code"]).strip().upper()
            if code in codes:
                raise CommandError("Duplicate campus code: %s" % code)
            codes.add(code)
            entry["code"] = code
            levels = entry.get("levels") or {}
            for level, perms in levels.items():
                if level not in VALID_LEVELS:
                    raise CommandError("Unknown level '%s' for campus %s." % (level, code))
                if not isinstance(perms, (list, tuple)) or len(perms) != 2:
                    raise CommandError("%s: levels need [can_enroll, can_collect_payments]." % code)
        for level, code in (data.get("move") or {}).items():
            if level not in VALID_LEVELS:
                raise CommandError("Unknown level in 'move': %s" % level)
            if str(code).strip().upper() not in codes:
                raise CommandError("Move target '%s' is not a configured campus." % code)
        return data

    def handle(self, *args, **options):
        data = self._load(options["config"])
        dry = options["dry_run"]
        config = SchoolConfiguration.objects.first()
        default_address = ""
        if config:
            default_address = ", ".join(
                part for part in (
                    getattr(config, "address_line1", ""),
                    getattr(config, "address_line2", ""),
                    getattr(config, "city", ""),
                    getattr(config, "province", ""),
                ) if part and part.strip()
            )

        with transaction.atomic():
            for entry in data["campuses"]:
                code = entry["code"]
                address = str(entry.get("address") or "").strip() or default_address
                campus = Campus.objects.filter(code=code).first()
                changes = []
                if campus is None:
                    self.stdout.write("CREATE campus %s (%s)" % (entry["name"], code))
                    if dry:
                        continue
                    campus = Campus.objects.create(
                        name=entry["name"], code=code, address=address,
                        is_active=bool(entry.get("is_active", True)),
                    )
                else:
                    for field, value in (("name", entry["name"]), ("address", address),
                                         ("is_active", bool(entry.get("is_active", True)))):
                        if getattr(campus, field) != value:
                            changes.append("%s: %r -> %r" % (field, getattr(campus, field), value))
                            setattr(campus, field, value)
                    if changes:
                        self.stdout.write("UPDATE campus %s: %s" % (code, "; ".join(changes)))
                        if not dry:
                            campus.save()

                wanted = set(entry.get("levels") or {})
                for level, perms in (entry.get("levels") or {}).items():
                    can_enroll, can_collect = bool(perms[0]), bool(perms[1])
                    row = CampusLevel.objects.filter(campus=campus, level=level).first()
                    if row is None:
                        self.stdout.write("  CREATE level %s [%s,%s] at %s" %
                                          (level, can_enroll, can_collect, code))
                        if not dry:
                            CampusLevel.objects.create(
                                campus=campus, level=level,
                                can_enroll=can_enroll, can_collect_payments=can_collect,
                            )
                    elif (row.can_enroll, row.can_collect_payments) != (can_enroll, can_collect):
                        self.stdout.write("  UPDATE level %s at %s: [%s,%s] -> [%s,%s]" %
                                          (level, code, row.can_enroll,
                                           row.can_collect_payments, can_enroll, can_collect))
                        if not dry:
                            row.can_enroll, row.can_collect_payments = can_enroll, can_collect
                            row.save(update_fields=["can_enroll", "can_collect_payments"])
                extra = CampusLevel.objects.filter(campus=campus).exclude(level__in=wanted)
                if extra.exists():
                    self.stdout.write("  REMOVE levels %s from %s" %
                                      (sorted(extra.values_list("level", flat=True)), code))
                    if not dry:
                        extra.delete()

            for level, code in (data.get("move") or {}).items():
                code = str(code).strip().upper()
                target = Campus.objects.filter(code=code).first()
                legacy = to_legacy_level(level)
                counts = {
                    "students": Student.objects.filter(level_type=legacy).count(),
                    "sections": Section.objects.filter(level_type=legacy).count(),
                    "strands": Strand.objects.filter(level=level).count(),
                }
                if target is None:
                    if dry:
                        self.stdout.write("PLAN move %s -> %s: %s (campus will be created)" %
                                          (level, code, counts))
                    else:
                        self.stdout.write("SKIP move %s -> %s (campus not present)" % (level, code))
                    continue
                if dry:
                    self.stdout.write("PLAN move %s -> %s: %s" % (level, code, counts))
                    continue
                moved = {
                    "students": Student.objects.filter(level_type=legacy)
                    .exclude(campus=target).update(campus=target),
                    "sections": Section.objects.filter(level_type=legacy)
                    .exclude(campus=target).update(campus=target),
                    "strands": Strand.objects.filter(level=level)
                    .exclude(campus=target).update(campus=target),
                }
                if any(moved.values()):
                    self.stdout.write("MOVE %s -> %s: %s" % (level, code, moved))

            if dry:
                transaction.set_rollback(True)
                self.stdout.write(self.style.WARNING("DRY RUN — no changes saved."))
            else:
                self.stdout.write(self.style.SUCCESS("Campus configuration applied."))
