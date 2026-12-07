from django.db import migrations


LEVELS = ("COLLEGE", "TESDA", "SHS")


def create_default(apps, schema_editor):
    Campus = apps.get_model("campuses", "Campus")
    CampusLevel = apps.get_model("campuses", "CampusLevel")
    if Campus.objects.filter(code="DEFAULT").exists():
        return
    name = "Default Campus"
    address = ""
    try:
        Config = apps.get_model("school_config", "SchoolConfiguration")
        config = Config.objects.first()
        if config:
            name = (config.school_short_name or config.school_name or name).strip()
            address = ", ".join(
                part for part in (
                    getattr(config, "address_line1", ""),
                    getattr(config, "address_line2", ""),
                    getattr(config, "city", ""),
                    getattr(config, "province", ""),
                ) if part and part.strip()
            )
    except LookupError:
        pass
    campus = Campus.objects.create(
        name=name[:150], code="DEFAULT", address=address, is_active=True
    )
    for level in LEVELS:
        CampusLevel.objects.create(
            campus=campus, level=level,
            can_enroll=True, can_collect_payments=True,
        )


def remove_default(apps, schema_editor):
    apps.get_model("campuses", "CampusLevel").objects.filter(
        campus__code="DEFAULT"
    ).delete()
    apps.get_model("campuses", "Campus").objects.filter(code="DEFAULT").delete()


class Migration(migrations.Migration):
    dependencies = [
        ("campuses", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(create_default, remove_default),
    ]
