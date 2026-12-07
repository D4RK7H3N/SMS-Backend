"""Campus business rules, enforced server-side.

Model ``clean()`` uses Django's ValidationError; serializers use DRF's, so the
raising helpers take an ``error_class``. Nothing here depends on the UI.
"""
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Q

from rest_framework.serializers import ValidationError as DrfValidationError

from .levels import to_campus_level
from .models import Campus, CampusLevel
from .permissions import allowed_campus_ids


def campus_levels(campus, permission="enroll"):
    """Levels a campus may enroll or collect payments for."""
    if campus is None:
        return set()
    qs = CampusLevel.objects.filter(campus=campus)
    if permission == "enroll":
        qs = qs.filter(can_enroll=True)
    elif permission == "collect":
        qs = qs.filter(can_collect_payments=True)
    return set(qs.values_list("level", flat=True))


def level_for_student(student):
    """The campus level of a student (SHS/BUN/COL -> SHS/TESDA/COLLEGE)."""
    return to_campus_level(getattr(student, "level_type", None))


def require_enrollment(campus, level, error_class=DjangoValidationError):
    if campus is None or not level:
        return
    if level not in campus_levels(campus, "enroll"):
        raise error_class({
            "campus": "%s is not permitted to enroll %s learners." %
                      (campus.name, level.title())
        })


def require_payment(campus, student, error_class=DjangoValidationError):
    if campus is None or student is None:
        return
    level = level_for_student(student)
    if not level:
        return
    if level not in campus_levels(campus, "collect"):
        raise error_class({
            "campus": "%s is not permitted to collect %s payments. "
                      "Use a campus where %s payments are allowed." %
                      (campus.name, level.title(), level.title())
        })


def find_campus(value):
    """Resolve a campus supplied as an id, a code, or a model instance."""
    if isinstance(value, Campus):
        return value
    text = str(value or "").strip()
    if not text:
        return None
    query = Q(pk=int(text)) if text.isdigit() else Q(code=text.upper())
    return Campus.objects.filter(query).first()


def resolve_payment_campus(request, attrs=None, error_class=DrfValidationError):
    """Where a payment belongs: explicit field, terminal campus, or sole campus."""
    attrs = attrs or {}
    value = attrs.get("campus")
    if value not in (None, ""):
        campus = find_campus(value)
        if campus is None:
            raise error_class({"campus": "Unknown campus."})
        return campus
    from school_pos.middleware import resolve_terminal
    terminal = resolve_terminal(request)
    if terminal is not None and terminal.campus_id:
        return terminal.campus
    ids = allowed_campus_ids(request.user)
    if len(ids) == 1:
        return Campus.objects.get(pk=next(iter(ids)))
    student = attrs.get("student")
    if student is not None and getattr(student, "campus_id", None):
        return student.campus
    raise error_class({
        "campus": "Specify a campus for this walk-in payment — your account can use several."
    })


def enforce_payment_campus(request, student, data=None):
    """Resolve and validate the campus for a hand-written payment create."""
    campus = resolve_payment_campus(request, data, error_class=DrfValidationError)
    require_payment(campus, student, error_class=DrfValidationError)
    return campus


def allowed_levels_for_request(request):
    """Levels to show for sections/programs, or None when unrestricted."""
    ids = allowed_campus_ids(request.user)
    param = getattr(request, "query_params", {}).get("campus")
    if param:
        campus = find_campus(param)
        if campus is None or campus.pk not in ids:
            return set()
        ids = {campus.pk}
    if len(ids) == 1:
        return campus_levels(Campus.objects.get(pk=next(iter(ids))), "enroll")
    return None


class CampusRulesModelMixin:
    """Add to models whose campus assignment must obey level permissions."""

    def clean(self):
        super().clean()
        from students.models import Student

        if isinstance(self, Student):
            require_enrollment(self.campus, level_for_student(self))
        else:
            require_payment(self.campus, getattr(self, "student", None))


class CampusPaymentValidationMixin:
    """Add to payment serializers so permission checks run on every write."""

    def validate(self, attrs):
        attrs = super().validate(attrs)
        request = self.context.get("request")
        if request is None:
            return attrs
        campus = resolve_payment_campus(
            request, attrs, error_class=DrfValidationError
        )
        student = attrs.get("student") or getattr(self.instance, "student", None)
        require_payment(campus, student, error_class=DrfValidationError)
        attrs["campus"] = campus
        return attrs
