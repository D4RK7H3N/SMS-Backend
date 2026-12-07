from django.db import models


class Campus(models.Model):
    """A physical school campus. All campus identity is data, never code."""

    name = models.CharField(max_length=150)
    code = models.CharField(max_length=30, unique=True)
    address = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "campuses"
        ordering = ["name"]

    def __str__(self):
        return self.name


class CampusLevel(models.Model):
    """What a campus is allowed to enroll and collect payments for."""

    LEVEL_CHOICES = [
        ("COLLEGE", "College"),
        ("TESDA", "TESDA / Bundled"),
        ("SHS", "Senior High School"),
    ]

    campus = models.ForeignKey(Campus, on_delete=models.CASCADE, related_name="levels")
    level = models.CharField(max_length=10, choices=LEVEL_CHOICES)
    can_enroll = models.BooleanField(default=True)
    can_collect_payments = models.BooleanField(default=True)

    class Meta:
        db_table = "campus_levels"
        unique_together = ["campus", "level"]
        ordering = ["campus__name", "level"]

    def __str__(self):
        return "%s — %s" % (self.campus, self.get_level_display())
