"""Level vocabulary translation.

Existing data uses SHS / BUN / COL; the campus configuration uses SHS / TESDA /
COLLEGE. BUN is the 2-year TESDA-accredited bundled programme.
"""
LEGACY_TO_CAMPUS = {"SHS": "SHS", "BUN": "TESDA", "COL": "COLLEGE"}
CAMPUS_TO_LEGACY = {value: key for key, value in LEGACY_TO_CAMPUS.items()}


def to_campus_level(value):
    """Existing code (SHS/BUN/COL) -> campus level (SHS/TESDA/COLLEGE)."""
    if not value:
        return ""
    return LEGACY_TO_CAMPUS.get(str(value).strip().upper(), "")


def to_legacy_level(value):
    """Campus level (SHS/TESDA/COLLEGE) -> existing code (SHS/BUN/COL)."""
    if not value:
        return ""
    return CAMPUS_TO_LEGACY.get(str(value).strip().upper(), "")
