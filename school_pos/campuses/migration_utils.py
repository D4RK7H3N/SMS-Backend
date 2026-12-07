"""Helpers shared by the three-phase multi-campus migrations.

These operate on the historical ``apps`` registry supplied by Django, so they
work at any point in the migration history.
"""
from .levels import LEGACY_TO_CAMPUS


def default_campus(apps):
    Campus = apps.get_model("campuses", "Campus")
    campus = Campus.objects.filter(code="DEFAULT").first()
    if campus is None:
        campus = Campus.objects.order_by("id").first()
    return campus


def backfill_campus(apps, label, field="campus"):
    """Assign the default campus to every row of ``label`` that lacks one."""
    campus = default_campus(apps)
    if campus is None:
        return
    Model = apps.get_model(label)
    Model.objects.filter(**{"%s__isnull" % field: True}).update(**{field: campus})


def clear_campus(apps, label, field="campus"):
    """Reverse of ``backfill_campus``: only clear rows still on the default."""
    campus = default_campus(apps)
    if campus is None:
        return
    Model = apps.get_model(label)
    Model.objects.filter(**{field: campus}).update(**{field: None})


def backfill_strand_level(apps):
    Strand = apps.get_model("tracks", "Strand")
    for strand in Strand.objects.filter(level__isnull=True).select_related("track"):
        level = LEGACY_TO_CAMPUS.get((strand.track.level_type or "").upper())
        if level:
            Strand.objects.filter(pk=strand.pk).update(level=level)


def backfill_course_level(apps):
    Course = apps.get_model("tracks", "Course")
    for course in Course.objects.filter(level__isnull=True):
        level = LEGACY_TO_CAMPUS.get((course.level_type or "").upper())
        if level:
            Course.objects.filter(pk=course.pk).update(level=level)


def clear_levels(apps):
    apps.get_model("tracks", "Strand").objects.update(level=None)
    apps.get_model("tracks", "Course").objects.update(level=None)


def backfill_staff(apps):
    """Create missing profiles, assign the default campus, flag superusers."""
    User = apps.get_model("auth", "User")
    StaffProfile = apps.get_model("staff", "StaffProfile")
    campus = default_campus(apps)
    for user in User.objects.filter(is_staff=True):
        profile, _created = StaffProfile.objects.get_or_create(user_id=user.pk)
        if campus is not None:
            profile.campuses.add(campus)
        if user.is_superuser and not profile.all_campuses:
            profile.all_campuses = True
            profile.save(update_fields=["all_campuses"])


def clear_staff(apps):
    campus = default_campus(apps)
    StaffProfile = apps.get_model("staff", "StaffProfile")
    if campus is not None:
        for profile in StaffProfile.objects.all():
            profile.campuses.remove(campus)
    StaffProfile.objects.update(all_campuses=False)
