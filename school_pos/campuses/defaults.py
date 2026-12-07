"""Safe default used by rows created before a campus is explicitly chosen."""


def default_campus_id():
    """The configured DEFAULT campus, or the oldest campus as a fallback."""
    from .models import Campus

    campus = Campus.objects.filter(code="DEFAULT").first()
    if campus is None:
        campus = Campus.objects.order_by("id").first()
    return campus.pk if campus else None
