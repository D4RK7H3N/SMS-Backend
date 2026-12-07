"""Shared student-import pipeline.

The old ``StudentViewSet.bulk_upload`` parsed the spreadsheet, guessed the
columns and wrote the students all in one long method. That made it impossible
to show an operator what was understood before any student was written, and it
only ever read the first worksheet.

This module holds the reusable units:

* ``read_sheets``       - load every worksheet (.xlsx/.xls) or the .csv
* ``detect_header_row`` - find the real header row, not necessarily row 1
* ``build_header_map``  - map unfamiliar headings onto student fields
* ``sheet_context``     - year/section/strand from title rows and sheet names
* ``extract_records``   - one preview row per student, with issues
* ``commit_records``    - apply reviewed rows (the old create/update logic)

The HTTP views stay thin; ``bulk_upload`` (the unchanged fast path used by the
scripts) and the new preview/commit actions share all of this code.
"""
from __future__ import annotations

import csv
import hashlib
import io
import os
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Sum
from django.utils import timezone
from openpyxl import load_workbook

from campuses.levels import to_campus_level
from campuses.models import Campus
from campuses.rules import find_campus, require_enrollment

from students.models import Student
from tracks.models import Course, Section, Strand
from tuition.models import TuitionPayment


# ---------------------------------------------------------------------------
# Field names carried between preview, review screen and commit.
# ---------------------------------------------------------------------------
RECORD_FIELDS = (
    "lrn", "first_name", "middle_name", "last_name", "gender", "dob",
    "address", "contact_number", "guardian_name", "guardian_contact",
    "guardian_address", "level_type", "grade_level", "enrollment_status",
    "strand", "course", "section", "school_year", "tuition", "amount_paid",
    "payment_method", "campus",
)

NAME_ALIASES = (
    "name", "nameofstudent", "nameofstudents", "studentname", "studentsname",
    "fullname", "pupilname", "learnername", "student",
)
NAME_NEEDLES = ("name",)

HEADER_ALIASES = {
    "lrn": ("lrn", "lrnnumber", "lrnno", "learnerreferencenumber", "psa",
            "studentid", "studentnumber", "idnumber"),
    "first_name": ("firstname", "first", "fname", "givenname"),
    "middle_name": ("middlename", "middle", "mname"),
    "last_name": ("lastname", "last", "lname", "surname", "familyname"),
    "student_name": NAME_ALIASES,
    "gender": ("gender", "sex"),
    "address": ("homeaddress", "studentaddress", "address", "residence",
                "addresshome"),
    "dob": ("dob", "dateofbirth", "birthday", "birthdate", "bd",
            "dateofbirthddmmyyyy"),
    "contact_number": ("contactnumber", "contactno", "contact", "phone",
                       "phonenumber", "cellphone", "cellnumber", "mobile"),
    "guardian_name": ("guardian", "guardianname", "guardianparent",
                      "guardianparentname", "parent", "parentname"),
    "strand": ("strand", "strands", "strandcourse", "trackstrand", "track",
               "trackstrands", "specialization", "program", "programme",
               "qualification", "coursecode"),
    "course": ("course", "courses", "coursecodename", "qualification"),
    "section": ("section", "sectionname", "sec", "block", "class",
                "classname", "sectionassignment", "sectioncode", "homeroom",
                "classsection"),
    "grade_level": ("gradelevel", "grade", "yearlevel", "year", "level",
                    "shsgrade", "collegeyear", "gradeyear", "gradeandyear",
                    "yeargrade", "g11", "g12"),
    "level_type": ("leveltype", "leveltypeshscolbun", "level", "tracktype"),
    "school_year": ("schoolyear", "academicyear", "sy", "sydescription",
                    "schoolyearsy"),
    "tuition": ("tuition", "tuitionfee", "tuitionbalance", "tuitionamount"),
    "amount_paid": ("amountpaid", "tuitionpaid", "paid", "paidamount"),
    "payment_method": ("paymentmethod", "method", "modeofpayment"),
}

HEADER_SUBSTRINGS = {
    "student_name": ("name",),
    "section": ("section", "block", "class"),
    "strand": ("strand", "track", "qualification", "program"),
    "course": ("course",),
    "grade_level": ("grade", "year", "level"),
    "tuition": ("tuition",),
    "amount_paid": ("paid",),
    "school_year": ("schoolyear", "academicyear"),
    "address": ("address",),
    "contact_number": ("contact", "phone", "mobile"),
    "guardian_name": ("guardian", "parent"),
    "dob": ("birth",),
    "gender": ("gender", "sex"),
}

# Words that identify a heading cell when we score candidate header rows.
HEADER_TOKENS = (
    "name", "lrn", "psa", "section", "block", "class", "strand", "track",
    "course", "grade", "year", "level", "birth", "gender", "sex", "address",
    "contact", "phone", "guardian", "parent", "tuition", "paid", "schoolyear",
    "academicyear", "signature",
)


# ---------------------------------------------------------------------------
# Helpers moved out of views.py (kept as-is so both paths behave the same).
# ---------------------------------------------------------------------------
def canonical_grade_level(raw, level_type, shs_grade, college_year):
    text = (raw or "").strip()
    low = text.lower()
    if not low:
        return ""
    if low in ("graduated", "graduate", "grad"):
        return "Graduated"
    if level_type == "SHS":
        if "12" in low:
            return "Grade 12"
        if "11" in low:
            return "Grade 11"
        return text
    if level_type == "BUN":
        if low.startswith("2") or "second" in low:
            return "2nd Year Bundled"
        if low.startswith("1") or "first" in low:
            return "1st Year Bundled"
        return text
    return text


def canonical_level_type(raw, grade_level):
    value = (raw or "").strip().upper().replace(" ", "")
    if value in ("SHS", "SH", "SENIORHIGHSCHOOL", "SENIORHIGH"):
        return "SHS"
    if value in ("BUN", "BUNDLED", "TESDA", "TVL"):
        return "BUN"
    if value in ("COL", "COLLEGE"):
        return "COL"
    low = (grade_level or "").strip().lower()
    if "grade" in low:
        return "SHS"
    if "bundled" in low or "tesda" in low or "year" in low:
        return "BUN"
    if "college" in low:
        return "COL"
    return "SHS"


def clean_lrn(value):
    text = str(value or "").strip()
    if not text:
        return ""
    if "e" in text.lower() and "+" in text:
        return ""
    if text.endswith(".0"):
        text = text[:-2]
    text = text.strip("'").replace(",", "").replace(" ", "").strip()
    if text.upper() in ("NA", "N/A", "NONE", "NULL", "NIL", "TBD", "?", "NO PSA"):
        return ""
    return text


def placeholder_lrn(last_name, first_name, dob):
    key = "%s|%s|%s" % (
        (last_name or "").strip().lower(),
        (first_name or "").strip().lower(),
        (dob or "").strip().lower(),
    )
    digits = hashlib.sha1(key.encode("utf-8")).hexdigest()
    number = int(digits[:11], 16) % 10 ** 11
    return "0%011d" % number


def parse_dob(value):
    if not value:
        return None
    if hasattr(value, "year"):
        return value.date() if hasattr(value, "date") else value
    text = str(value).strip()
    if not text:
        return None
    for fmt in (
        "%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%m/%d/%y", "%Y/%m/%d",
        "%d-%m-%Y", "%B %d, %Y", "%b %d, %Y", "%d %B %Y",
        "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M",
        "%d-%b-%y", "%d-%b-%Y", "%b %d, %Y", "%B %d, %Y", "%b. %d, %Y",
        "%m/%d.%Y", "%m-%d-%Y", "%d.%m.%Y",
    ):
        try:
            parsed = datetime.strptime(text, fmt).date()
        except ValueError:
            continue
        if parsed > date.today():
            return None
        return parsed
    tight = "".join(text.split())
    if tight != text:
        return parse_dob(tight)
    return None


def match_strand(value):
    text = (value or "").strip()
    if not text:
        return None
    strand = (
        Strand.objects.filter(name__iexact=text).first()
        or Strand.objects.filter(code__iexact=text).first()
    )
    if strand:
        return strand
    for candidate in Strand.objects.exclude(aliases__isnull=True).exclude(aliases=""):
        names = [a.strip().lower() for a in (candidate.aliases or "").split(",") if a.strip()]
        if text.lower() in names:
            return candidate
    return None


def match_course(value):
    text = (value or "").strip()
    if not text:
        return None
    course = (
        Course.objects.filter(name__iexact=text).first()
        or Course.objects.filter(code__iexact=text).first()
    )
    if course:
        return course
    for candidate in Course.objects.exclude(aliases__isnull=True).exclude(aliases=""):
        names = [a.strip().lower() for a in (candidate.aliases or "").split(",") if a.strip()]
        if text.lower() in names:
            return candidate
    return None


def current_school_year():
    from school_config.models import SchoolConfiguration
    cfg = SchoolConfiguration.objects.first()
    return (cfg.current_academic_year or "").strip() if cfg else ""


def sections_named_in_file(file_name):
    stem = os.path.splitext(os.path.basename(file_name or ""))[0].upper()
    compact = "".join(ch for ch in stem if ch.isalnum())
    if not compact:
        return []
    found = []
    for candidate in Section.objects.all().order_by("name"):
        name = (candidate.name or "").strip()
        key = "".join(ch for ch in name.upper() if ch.isalnum())
        if len(key) < 3 or key not in compact:
            continue
        found.append((compact.index(key), -len(key), name))
    found.sort()
    return [name for _, _, name in found]


def pick_section(level_type, grade_year, strand_obj, course_obj, counts):
    queryset = Section.objects.filter(level_type=level_type, grade_year=grade_year)
    if strand_obj is not None:
        queryset = queryset.filter(strand_id=strand_obj.id)
    elif course_obj is not None:
        queryset = queryset.filter(course_id=course_obj.id)
    else:
        return None
    candidates = list(queryset.order_by("name"))
    if not candidates:
        return None

    def student_count(name):
        if name not in counts:
            counts[name] = Student.objects.filter(section=name).count()
        return counts[name]

    return min(candidates, key=lambda s: (student_count(s.name), s.name)).name


def sync_grade_label(student):
    if student.level_type == "SHS":
        if student.shs_grade == "12":
            student.current_grade_level = "Grade 12"
        elif student.shs_grade == "11":
            student.current_grade_level = "Grade 11"
        elif student.shs_grade:
            student.current_grade_level = "Grade %s" % student.shs_grade
        else:
            student.current_grade_level = student.current_grade_level or "N/A"
    elif student.level_type in ("BUN", "COL"):
        if student.college_year == "1":
            student.current_grade_level = (
                "1st Year Bundled" if student.level_type == "BUN"
                else "College 1st Year"
            )
        elif student.college_year == "2":
            student.current_grade_level = (
                "2nd Year Bundled" if student.level_type == "BUN"
                else "College 2nd Year"
            )
        elif student.college_year in ("3", "4"):
            ordinal = "3rd" if student.college_year == "3" else "4th"
            student.current_grade_level = "College %s Year" % ordinal
    return student.current_grade_level


def apply_section_placement(student, section_obj):
    import re as _re
    if section_obj is None:
        return False
    changed = False
    if section_obj.strand_id:
        if student.strand_id != section_obj.strand_id:
            changed = True
        student.strand = section_obj.strand
        student.track_strand = section_obj.strand.name
    if section_obj.level_type and student.level_type != section_obj.level_type:
        student.level_type = section_obj.level_type
        changed = True
    grade = (section_obj.grade_year or "").strip()
    match = _re.search(r"(\d+)", grade)
    if match:
        num = match.group(1)
        if _re.search(r"year", grade, _re.IGNORECASE):
            if student.college_year != num:
                changed = True
            student.college_year = num
            if student.level_type == "SHS" and student.shs_grade is not None:
                student.shs_grade = None
                changed = True
        else:
            if student.shs_grade != num:
                changed = True
            student.shs_grade = num
            if student.level_type in ("BUN", "COL") and student.college_year is not None:
                student.college_year = None
                changed = True
    return changed


# ---------------------------------------------------------------------------
# 1. Read every sheet.
# ---------------------------------------------------------------------------
def read_sheets(payload, filename):
    """Return ``[{'name': str, 'rows': [list]}]`` for a spreadsheet upload."""
    lower = (filename or "").lower()
    sheets = []
    if lower.endswith(".xlsx"):
        workbook = load_workbook(io.BytesIO(payload), read_only=True, data_only=True)
        names = list(workbook.sheetnames)
        if "Student Data Enrollment" in names:
            names.remove("Student Data Enrollment")
            names.insert(0, "Student Data Enrollment")
        for name in names:
            rows = [list(row) for row in workbook[name].iter_rows(values_only=True)]
            sheets.append({"name": name, "rows": rows})
    elif lower.endswith(".xls"):
        import xlrd  # optional: only old .xls uploads need it

        book = xlrd.open_workbook(file_contents=payload)
        for sheet in book.sheets():
            rows = []
            for r in range(sheet.nrows):
                row = []
                for c in range(sheet.ncols):
                    cell = sheet.cell(r, c)
                    if cell.ctype == xlrd.XL_CELL_DATE:
                        try:
                            row.append(xlrd.xldate_as_datetime(cell.value, book.datemode))
                            continue
                        except Exception:
                            pass
                    if (cell.ctype == xlrd.XL_CELL_NUMBER
                            and float(cell.value).is_integer()):
                        row.append(int(cell.value))
                        continue
                    row.append(cell.value)
                rows.append(row)
            sheets.append({"name": sheet.name, "rows": rows})
    else:
        try:
            text = payload.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = payload.decode("cp1252", errors="replace")
        rows = [list(r) for r in csv.reader(io.StringIO(text))]
        sheets.append({"name": os.path.splitext(os.path.basename(filename or "sheet"))[0],
                       "rows": rows})
    return sheets


# ---------------------------------------------------------------------------
# 2. Find the real header row.
# ---------------------------------------------------------------------------
def _normal(value):
    return "".join(ch for ch in str(value or "").strip().lower() if ch.isalnum())


def _header_score(cells):
    score = 0
    for cell in cells:
        normal = _normal(cell)
        if not normal:
            continue
        if any(token in normal for token in HEADER_TOKENS):
            score += 1
    return score


def detect_header_row(rows, max_scan=15):
    """Best-scoring header row in the first ``max_scan`` rows.

    Returns ``(index, headers)`` or ``(None, [])`` when no row looks like a
    header. Blank headings are kept as ``''`` so column positions never move.
    """
    best_index, best_score, best_headers = None, 0, []
    for index, row in enumerate(rows[:max_scan]):
        score = _header_score(row)
        if score > best_score:
            best_index, best_score, best_headers = index, score, list(row)
    if best_index is None or best_score < 2:
        return None, []
    headers = []
    for value in best_headers:
        if value in (None, ""):
            headers.append("")
        else:
            headers.append(str(value).strip().lower())
    return best_index, headers


def row_to_dict(headers, row):
    """Map a spreadsheet row onto lower-case (possibly suffixed) headings."""
    data = {}
    for index, header in enumerate(headers):
        if not header:
            continue
        value = row[index] if index < len(row) else ""
        key = header
        if key in data:
            suffix = 2
            while "%s__%d" % (header, suffix) in data:
                suffix += 1
            key = "%s__%d" % (header, suffix)
        data[key] = value if value is not None else ""
    return data


# ---------------------------------------------------------------------------
# 3. Column mapping.
# ---------------------------------------------------------------------------
def build_header_map(headers):
    """Map fields to the spreadsheet column key that supplies them."""
    header_list = list(headers)
    norm_first = {}
    norm_all = {}
    for index, header in enumerate(header_list):
        normal = _normal(header)
        norm_first.setdefault(normal, index)
        norm_all.setdefault(normal, []).append(index)

    def row_key(index):
        original = header_list[index]
        seen = sum(1 for h in header_list[:index] if h == original)
        return original if seen == 0 else "%s__%d" % (original, seen + 1)

    def match(aliases, needles=()):
        # Every occurrence matters: a sheet repeats Address/Contact for the
        # student and the guardian, and the guardian copy is the later one.
        found = []
        for alias in aliases:
            for index in norm_all.get(alias, []):
                if index not in found:
                    found.append(index)
        for norm_key, indices in norm_all.items():
            if norm_key and any(n in norm_key for n in needles):
                for index in indices:
                    if index not in found:
                        found.append(index)
        return sorted(found)

    def pick(aliases, needles=(), after=None, occurrence=0):
        found = match(aliases, needles)
        if after is not None:
            later = [i for i in found if i > after]
            if later:
                found = later
        if not found:
            return None
        return row_key(found[min(occurrence, len(found) - 1)])

    hmap = {}
    for field, aliases in HEADER_ALIASES.items():
        key = pick(aliases, HEADER_SUBSTRINGS.get(field, ()))
        if key:
            hmap[field] = key

    address_index = norm_first.get(_normal(hmap.get("address", "")))
    hmap["guardian_address"] = pick(
        ("guardianaddress", "guardianparentaddress"), ("address",),
        after=address_index,
    )
    contact_index = norm_first.get(_normal(hmap.get("contact_number", "")))
    hmap["guardian_contact"] = pick(
        ("guardiancontact", "guardiancontactnumber", "guardianparentcontact",
         "guardianphone", "parentcontact"), ("contact", "phone", "mobile"),
        after=contact_index,
    )

    # "First Name" / "Last Name" are parts of one name, not another copy of
    # the class list. Only whole-name columns can be duplicate name blocks.
    name_indices = [
        index for index in match(NAME_ALIASES, NAME_NEEDLES)
        if not any(part in _normal(header_list[index])
                   for part in ("first", "middle", "last", "surname", "given",
                                "fname", "lname", "mname"))
    ]
    hmap["_name_columns"] = [(index, row_key(index)) for index in name_indices]
    hmap["_name_index"] = name_indices[0] if name_indices else None
    return hmap


def _value(data, key, *legacy):
    for candidate in (key,) + legacy:
        if candidate and candidate in data and data[candidate] not in (None, ""):
            return data[candidate]
    return ""


def _display(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()[:10]
    return str(value).strip() if value is not None else ""


# ---------------------------------------------------------------------------
# 4. Title/context resolution.
# ---------------------------------------------------------------------------
def _section_key(text, drop_prefix=False):
    key = "".join(ch for ch in str(text or "").upper() if ch.isalnum())
    if drop_prefix:
        key = re.sub(r"^(G|GRADE)?\d+(ST|ND|RD|TH)?YEAR?", "", key)
    return key


def _fuzzy_section(text):
    """Find an existing section named in ``text`` (title, sheet or file name)."""
    if not text:
        return None
    candidates = list(Section.objects.all().order_by("name"))
    whole = _section_key(text)
    parts = [p for p in re.split(r"[-–—_|\s]+", str(text)) if p.strip()]
    for part in reversed(parts):
        key = _section_key(part, drop_prefix=True)
        if len(key) < 2:
            continue
        for section in candidates:
            name_key = _section_key(section.name, drop_prefix=True)
            if name_key and (key == name_key or key in name_key or name_key in key):
                return section
    for section in candidates:
        name_key = _section_key(section.name, drop_prefix=True)
        if len(name_key) >= 3 and name_key in whole:
            return section
    return None


def _year_from_text(text):
    upper = str(text or "").upper()
    match = re.search(r"(?:GRADE|G)\s*[-]?\s*(1[12])", upper)
    if match:
        return "Grade %s" % match.group(1), "SHS"
    if re.search(r"\b2(?:ND)?\s*YEAR\b|\b2(?:ND)?\s*YEAR BUNDLED\b", upper):
        return "2nd Year", "BUN"
    if re.search(r"\b1(?:ST)?\s*YEAR\b|\b1(?:ST)?\s*YEAR BUNDLED\b", upper):
        return "1st Year", "BUN"
    # A school letterhead says "COLLEGE SAGAY CITY" - that is not a year
    # level. Only take COL from a short, standalone wording.
    if re.search(r"\bCOLLEGE\b", upper) and not re.search(r"USAT|SAGAY|INC\.", upper):
        return "", "COL"
    return "", ""


def sheet_context(sheet, filename, header_index):
    """Year level, section and strand/course suggested by a sheet's title."""
    rows = sheet.get("rows") or []
    above = rows[:header_index] if header_index else rows[:8]
    texts = [sheet.get("name", "")]
    for row in above:
        for cell in row:
            text = _display(cell)
            if text:
                texts.append(text)
    if filename:
        texts.append(os.path.splitext(os.path.basename(filename))[0])

    # A grade wording ("G12") outranks a bundled-year wording, which in turn
    # outranks a stray "COLLEGE" in a letterhead.
    year, level_type = "", ""
    best_rank = 99
    for text in texts:
        found_year, found_level = _year_from_text(text)
        rank = {"SHS": 0, "BUN": 1, "COL": 2}.get(found_level, 3)
        if found_level and rank < best_rank:
            best_rank, year, level_type = rank, found_year, found_level

    section_obj = None
    for text in texts:
        section_obj = _fuzzy_section(text)
        if section_obj:
            break

    # Even when the section has not been created yet, the class name is known:
    # "GIDEON" is the sheet name and the part after the dash in "SMAW NC I -
    # GIDEON". Offer it as the default so the review screen is not guessing.
    section_name = ""
    if not section_obj:
        sheet_name = (sheet.get("name") or "").strip()
        if sheet_name and len(sheet_name.split()) == 1:
            section_name = sheet_name
        else:
            for text in texts[:len(above) + 1]:
                if "-" in text:
                    section_name = text.rsplit("-", 1)[-1].strip()
                    break

    strand_obj, course_obj = None, None
    for text in texts:
        parts = [text] + [p for p in re.split(r"[-–—_|]", text) if p.strip()]
        for part in parts:
            if strand_obj is None:
                strand_obj = match_strand(part.strip())
            if course_obj is None:
                course_obj = match_course(part.strip())
        if strand_obj or course_obj:
            break

    defaults = {
        "section": section_obj.name if section_obj else "",
        "level_type": level_type or (section_obj.level_type if section_obj else ""),
        "grade_level": year or (section_obj.grade_year if section_obj else ""),
        "strand": strand_obj.name if strand_obj else "",
        "course": course_obj.name if course_obj else "",
        "strand_id": strand_obj.id if strand_obj else None,
        "course_id": course_obj.id if course_obj else None,
    }
    if not section_obj:
        named = sections_named_in_file(filename or "")
        if named:
            defaults["section"] = named[0]
        elif section_name and not re.search(
            r"TALLY|SUMMARY|STUDENT DATA|ENROLLMENT|USAT", section_name, re.IGNORECASE
        ):
            defaults["section"] = section_name
    return defaults


def _choose_name_column(rows, header_index, name_columns):
    """Prefer the name column whose block carries MALE/FEMALE labels."""
    if not name_columns:
        return None, []
    best, best_labels = name_columns[0][0], -1
    for index, _key in name_columns:
        labels = 0
        for row in rows[header_index + 1:]:
            cell = _display(row[index] if index < len(row) else "").upper()
            if cell in ("MALE", "FEMALE"):
                labels += 1
        if labels > best_labels:
            best, best_labels = index, labels
    duplicates = [key for index, key in name_columns if index != best]
    return best, duplicates


def _parse_name(text):
    """Split 'Last, First Middle' or 'First Middle Last' into name fields."""
    text = str(text or "").strip()
    if not text:
        return "", "", ""
    if "," in text:
        last, rest = text.split(",", 1)
        parts = rest.strip().split()
        return (parts[0] if parts else "", " ".join(parts[1:]),
                last.strip())
    parts = text.split()
    if len(parts) >= 2:
        return parts[0], " ".join(parts[1:-1]), parts[-1]
    return parts[0], "", ""


# ---------------------------------------------------------------------------
# 5. Preview records + issues.
# ---------------------------------------------------------------------------
def _issue(field, code, message):
    return {"field": field, "code": code, "message": message}


def validate(values, defaults, campus=None):
    issues = []
    lrn = clean_lrn(values.get("lrn"))
    if not lrn or lrn.startswith("0"):
        issues.append(_issue("lrn", "missing_lrn",
                             "No usable LRN - a temporary number was assigned; type the real one below."))
    elif lrn != str(values.get("lrn", "")).strip():
        issues.append(_issue("lrn", "cleaned_lrn",
                             "LRN was cleaned (Excel rounding/quote) - check it before importing."))
    if not values.get("last_name") or not values.get("first_name"):
        issues.append(_issue("name", "missing_name", "Name could not be read - enter it below."))
    if not values.get("level_type") or not values.get("grade_level"):
        issues.append(_issue("grade_level", "unknown_year",
                             "Year level is unclear - set it in the sheet defaults or this row."))
    if not values.get("section"):
        issues.append(_issue("section", "unmatched_section",
                             "No section could be identified for this row."))
    level = to_campus_level(values.get("level_type"))
    if campus is not None and level:
        try:
            require_enrollment(campus, level, error_class=DjangoValidationError)
        except DjangoValidationError as exc:
            message = exc.messages[0] if getattr(exc, "messages", None) else str(exc)
            issues.append(_issue("campus", "enrollment_not_allowed",
                                 "Campus %s: %s" % (campus.name, message)))
    if not values.get("address"):
        issues.append(_issue("address", "missing_address",
                             "The sheet has no address for this student."))
    if values.get("dob") and parse_dob(values.get("dob")) is None:
        issues.append(_issue("dob", "bad_dob",
                             "Date of birth could not be read (check for a phone number)."))
    return issues


def extract_records(sheet, filename, hmap=None, defaults=None, campus=None):
    """Build preview records for one sheet. JSON-safe (no model instances)."""
    rows = sheet.get("rows") or []
    header_index, headers = detect_header_row(rows)
    if header_index is None:
        return {
            "sheet": sheet.get("name", ""), "header_row": None,
            "detected_columns": {}, "defaults": {}, "records": [],
            "skipped_reason": "No recognizable header row in the first 15 rows.",
            "name_column": None, "duplicate_name_columns": [],
        }
    if hmap is None:
        hmap = build_header_map(headers)
    if defaults is None:
        defaults = sheet_context(sheet, filename, header_index)

    name_index, duplicate_columns = _choose_name_column(
        rows, header_index, hmap.get("_name_columns", [])
    )
    name_key = next((key for index, key in hmap.get("_name_columns", [])
                     if index == name_index), "")

    records = []
    seen_names = set()
    current_gender = ""
    for offset, row in enumerate(rows[header_index + 1:], start=header_index + 2):
        cells = row_to_dict(headers, row)
        marker = _display(row[name_index] if name_index is not None and name_index < len(row) else "").upper()
        if marker in ("MALE", "FEMALE"):
            current_gender = "Male" if marker == "MALE" else "Female"
            continue
        full_name = _display(cells.get(name_key, "")) if name_key else ""
        lrn_raw = _display(_value(cells, hmap.get("lrn", ""), "lrn", "psa"))
        if not full_name and not lrn_raw:
            continue
        first, middle, last = _parse_name(full_name)
        first = _display(_value(cells, hmap.get("first_name", ""), "first name")) or first
        middle = _display(_value(cells, hmap.get("middle_name", ""), "middle name")) or middle
        last = _display(_value(cells, hmap.get("last_name", ""), "last name")) or last

        gender = _display(_value(cells, hmap.get("gender", ""), "gender")) or current_gender
        strand_raw = _display(_value(cells, hmap.get("strand", ""), "strand"))
        course_raw = _display(_value(cells, hmap.get("course", ""), "course"))
        values = {
            "lrn": lrn_raw,
            "first_name": first,
            "middle_name": middle,
            "last_name": last,
            "gender": gender.title() if gender else "",
            "dob": _display(_value(cells, hmap.get("dob", ""), "birthdate")),
            "address": _display(_value(cells, hmap.get("address", ""), "address")),
            "contact_number": _display(_value(cells, hmap.get("contact_number", ""), "contact number")),
            "guardian_name": _display(_value(cells, hmap.get("guardian_name", ""), "guardian")),
            "guardian_contact": _display(_value(cells, hmap.get("guardian_contact", ""), "guardian contact")),
            "guardian_address": _display(_value(cells, hmap.get("guardian_address", ""), "guardian address")),
            "level_type": _display(_value(cells, hmap.get("level_type", ""), "level type")) or defaults.get("level_type", ""),
            "grade_level": _display(_value(cells, hmap.get("grade_level", ""), "grade level", "year level")) or defaults.get("grade_level", ""),
            "enrollment_status": _display(_value(cells, hmap.get("enrollment_status", ""), "status")),
            "strand": strand_raw or defaults.get("strand", ""),
            "course": course_raw or defaults.get("course", ""),
            "section": _display(_value(cells, hmap.get("section", ""), "section")) or defaults.get("section", ""),
            "school_year": _display(_value(cells, hmap.get("school_year", ""), "school year")),
            "tuition": _display(_value(cells, hmap.get("tuition", ""), "tuition")),
            "amount_paid": _display(_value(cells, hmap.get("amount_paid", ""), "amount paid")),
            "payment_method": _display(_value(cells, hmap.get("payment_method", ""), "payment method")),
            "campus": str(campus.pk) if campus is not None else "",
        }
        if not values["enrollment_status"]:
            values["enrollment_status"] = "New"
        if not values["school_year"]:
            values["school_year"] = defaults.get("school_year") or current_school_year()
        if not values["lrn"]:
            values["lrn"] = placeholder_lrn(last, first, values["dob"])

        issues = validate(values, defaults, campus)
        if ((strand_raw or course_raw)
                and not match_strand(strand_raw) and not match_course(strand_raw)
                and not match_course(course_raw)):
            issues.append(_issue("strand", "unmatched_strand",
                                 "Strand/course wording does not match a school record."))
        name_key_check = (first.lower(), middle.lower(), last.lower())
        if name_key_check in seen_names:
            issues.append(_issue("name", "duplicate_name",
                                 "This name already appears in this sheet - kept as a separate row (twins?)."))
        seen_names.add(name_key_check)
        if duplicate_columns:
            issues.append(_issue("name", "duplicate_block_ignored",
                                 "A second name column in this sheet repeats these students - not imported twice."))
        records.append({
            "sheet": sheet.get("name", ""),
            "row": offset,
            "values": values,
            "issues": issues,
        })
    return {
        "sheet": sheet.get("name", ""),
        "header_row": header_index + 1,
        "detected_columns": {k: v for k, v in hmap.items()
                             if not k.startswith("_") and v},
        "defaults": defaults,
        "records": records,
        "skipped_reason": "",
        "name_column": name_index,
        "duplicate_name_columns": duplicate_columns,
    }


def build_preview(sheets, filename, campus=None):
    """Preview every sheet in an uploaded file. No database writes."""
    result = {"sheets": [], "records": [], "totals": {"sheets": 0, "records": 0, "issues": 0}}
    for sheet in sheets:
        name = (sheet.get("name") or "").lower()
        if any(word in name for word in ("tally", "summary", "total")):
            result["sheets"].append({
                "sheet": sheet.get("name", ""), "header_row": None,
                "detected_columns": {}, "defaults": {}, "records": [],
                "skipped_reason": "Summary/tally sheet - not a class list.",
                "name_column": None, "duplicate_name_columns": [], "record_count": 0,
            })
            continue
        preview = extract_records(sheet, filename, campus=campus)
        summary = {k: v for k, v in preview.items() if k != "records"}
        summary["record_count"] = len(preview["records"])
        result["sheets"].append(summary)
        result["records"].extend(preview["records"])
    result["totals"]["sheets"] = sum(1 for s in result["sheets"] if not s.get("skipped_reason"))
    result["totals"]["records"] = len(result["records"])
    result["totals"]["issues"] = sum(len(r.get("issues", [])) for r in result["records"])
    return result


# ---------------------------------------------------------------------------
# 6. Commit reviewed records (the original create/update behaviour).
# ---------------------------------------------------------------------------
def commit_records(records, progress=None, campus_ids=None):
    """Create/update students from reviewed rows; return the diagnostics dict."""
    created_count = 0
    updated_count = 0
    skipped_count = 0
    errors = []
    warnings = []
    seen_students = {}
    section_counts = {}
    sections_created = 0
    sections_updated = 0
    rows_with_section = 0
    rows_without_section = []
    unmapped_strands = {}
    strands_inherited = 0
    placeholder_lrns = 0
    placeholders_upgraded = 0
    merged_duplicates = 0
    rows_placed_by_file = 0
    school_year = current_school_year()

    allowed_campuses = set(campus_ids or [])
    total = max(1, len(records))
    for row_num, record in enumerate(records, start=2):
        try:
            values = record.get("values") or {}
            sheet_name = record.get("sheet", "")
            campus = find_campus(values.get("campus"))
            if campus is None:
                errors.append("Row %d: campus is required for import." % row_num)
                continue
            if campus.pk not in allowed_campuses:
                errors.append("Row %d: you are not allowed to import into campus %s." %
                              (row_num, campus.name))
                continue
            row_level = to_campus_level(values.get("level_type"))
            try:
                require_enrollment(campus, row_level, error_class=DjangoValidationError)
            except DjangoValidationError as exc:
                message = exc.messages[0] if getattr(exc, "messages", None) else str(exc)
                errors.append("Row %d: Campus %s: %s" % (row_num, campus.name, message))
                continue
            lrn = clean_lrn(values.get("lrn"))
            first_name = str(values.get("first_name") or "").strip()
            middle_name = str(values.get("middle_name") or "").strip()
            last_name = str(values.get("last_name") or "").strip()
            grade_level = str(values.get("grade_level") or "").strip()
            level_type = str(values.get("level_type") or "").strip().upper()
            track_strand = str(values.get("strand") or "").strip()
            sheet_course = str(values.get("course") or "").strip()
            section = str(values.get("section") or "").strip()
            address = str(values.get("address") or "").strip()
            guardian_address = str(values.get("guardian_address") or "").strip()
            gender = str(values.get("gender") or "").strip().title()
            if gender in ("M", "F"):
                gender = "Male" if gender == "M" else "Female"
            elif gender == "Famale":
                gender = "Female"
            dob = str(values.get("dob") or "").strip()
            contact_number = str(values.get("contact_number") or "").strip()
            guardian_name = str(values.get("guardian_name") or "").strip()
            guardian_contact = str(values.get("guardian_contact") or "").strip()
            enrollment_status = str(values.get("enrollment_status") or "New").strip()
            tuition = str(values.get("tuition") or "").strip()
            tuition_paid = str(values.get("amount_paid") or "").strip()
            tuition_method = str(values.get("payment_method") or "").strip() or "Cash"
            row_school_year = str(values.get("school_year") or "").strip() or school_year

            if not lrn and not last_name and not first_name:
                skipped_count += 1
                continue
            used_placeholder = False
            upgraded_lrn = False
            if not lrn:
                lrn = placeholder_lrn(last_name, first_name, dob)
                placeholder_lrns += 1
                used_placeholder = True

            if not lrn or not last_name or not first_name:
                errors.append("Row %d: Missing required fields (LRN='%s', FirstName='%s', LastName='%s')" %
                              (row_num, lrn, first_name, last_name))
                continue

            level_type = canonical_level_type(level_type, grade_level)
            if enrollment_status not in ("New", "Continuing", "Transferee", "ALS Graduate"):
                enrollment_status = "New"

            tuition_fee = None
            if tuition:
                try:
                    tuition_fee = Decimal(str(tuition).replace(",", ""))
                except (InvalidOperation, TypeError, ValueError):
                    warnings.append("Row %d: tuition '%s' is not a number - skipped." % (row_num, tuition))
            tuition_paid_amount = Decimal("0")
            if tuition_paid:
                try:
                    tuition_paid_amount = Decimal(str(tuition_paid).replace(",", ""))
                except (InvalidOperation, TypeError, ValueError):
                    tuition_paid_amount = Decimal("0")
                    warnings.append("Row %d: amount paid '%s' is not a number - treated as 0." %
                                    (row_num, tuition_paid))

            shs_grade = None
            college_year = None
            if level_type == "SHS":
                shs_grade = "12" if "12" in grade_level else "11"
            elif level_type in ("BUN", "COL"):
                college_year = "2" if "2" in grade_level else "1"

            canonical_grade = canonical_grade_level(grade_level, level_type, shs_grade, college_year)
            is_graduated_row = canonical_grade == "Graduated"
            if is_graduated_row:
                enrollment_status = "Graduated"
                shs_grade = None
                college_year = None

            strand_obj = None
            course_obj = None
            if track_strand:
                strand_obj = match_strand(track_strand)
                if not strand_obj:
                    course_obj = match_course(track_strand)
            if sheet_course and not course_obj:
                course_obj = match_course(sheet_course)
                if not course_obj and not strand_obj:
                    strand_obj = match_strand(sheet_course)

            # A section named in a column, a sheet title or the file name is
            # authoritative; an empty section falls back to the emptiest
            # section of the strand/course, as the old importer did.
            if not section and not is_graduated_row:
                if (strand_obj or course_obj):
                    if level_type == "SHS":
                        target_year = "Grade 12" if shs_grade == "12" else "Grade 11"
                    elif level_type in ("BUN", "COL"):
                        target_year = "2nd Year" if college_year == "2" else "1st Year"
                    else:
                        target_year = ""
                    placed = pick_section(level_type, target_year, strand_obj, course_obj, section_counts)
                    if placed:
                        section = placed
                        rows_placed_by_file += 1
                        section_counts[placed] = section_counts.get(placed, 0) + 1

            if section:
                rows_with_section += 1
            elif len(rows_without_section) < 6:
                rows_without_section.append("Row %d (LRN %s)" % (row_num, lrn))

            section_obj = None
            if section and not is_graduated_row:
                grade_year = ""
                if level_type == "SHS":
                    grade_year = "Grade 12" if shs_grade == "12" else "Grade 11"
                elif level_type == "BUN":
                    grade_year = "2nd Year" if college_year == "2" else "1st Year"
                section_defaults = {"level_type": level_type, "grade_year": grade_year or None}
                if strand_obj:
                    section_defaults["strand"] = strand_obj
                if course_obj:
                    section_defaults["course"] = course_obj
                section_obj, created_section = Section.objects.get_or_create(
                    name=section, defaults=section_defaults,
                )
                if created_section:
                    sections_created += 1
                else:
                    changed_fields = []
                    for field, value in section_defaults.items():
                        if field in ("strand", "course"):
                            if getattr(section_obj, "%s_id" % field, None):
                                continue
                        if value and getattr(section_obj, field, None) != value:
                            setattr(section_obj, field, value)
                            changed_fields.append(field)
                    if changed_fields:
                        section_obj.save(update_fields=changed_fields)
                        sections_updated += 1

            if section_obj is not None:
                if not strand_obj and not course_obj and getattr(section_obj, "strand_id", None):
                    strand_obj = section_obj.strand
                    strands_inherited += 1
                if (not course_obj and getattr(section_obj, "course_id", None)
                        and section_obj.level_type in ("BUN", "COL")):
                    course_obj = section_obj.course
            if not strand_obj and not course_obj and (track_strand or sheet_course):
                unmapped = track_strand or sheet_course
                unmapped_strands[unmapped] = unmapped_strands.get(unmapped, 0) + 1
            if level_type in ("BUN", "COL") and course_obj is not None:
                strand_obj = None
            elif level_type == "SHS" and strand_obj is not None:
                course_obj = None

            provided = {
                "campus": campus,
                "first_name": first_name,
                "last_name": last_name,
                "middle_name": middle_name,
                "level_type": level_type,
                "enrollment_status": enrollment_status,
                "shs_grade": shs_grade,
                "college_year": college_year,
                "track_strand": (strand_obj.name if strand_obj else
                                 (course_obj.name if course_obj else
                                  (track_strand or sheet_course or None))),
                "section": section or None,
                "current_grade_level": canonical_grade or None,
                "address": address or None,
                "gender": gender or None,
                "date_of_birth": parse_dob(dob) if dob else None,
                "contact_number": contact_number or None,
                "guardian_name": guardian_name or None,
                "guardian_contact": guardian_contact or None,
                "guardian_address": guardian_address or None,
            }
            if is_graduated_row:
                provided["status"] = "Graduated"
                provided["graduated_sy"] = current_school_year() or None
            if strand_obj:
                provided["strand"] = strand_obj
            if course_obj:
                provided["course_fk"] = course_obj
                provided["course"] = course_obj.name
            if row_school_year:
                provided["school_year"] = row_school_year

            person_key = (
                (first_name or "").strip().lower(),
                (middle_name or "").strip().lower(),
                (last_name or "").strip().lower(),
                parse_dob(dob) if dob else None,
            )
            seen = seen_students.get(person_key)
            if seen is not None:
                if lrn and seen.lrn != lrn:
                    clash = Student.objects.filter(lrn=lrn).exclude(pk=seen.pk).first()
                    if clash:
                        clash.delete()
                        merged_duplicates += 1
                    seen.lrn = lrn
                    upgraded_lrn = True
                student = seen
            else:
                student = Student.objects.filter(lrn=lrn).first()
                if student is None:
                    for variant in (lrn + "'", "'" + lrn):
                        student = Student.objects.filter(lrn=variant).first()
                        if student:
                            student.lrn = lrn
                            upgraded_lrn = True
                            break
            if student is None and first_name and last_name and dob:
                same_person = Student.objects.filter(
                    last_name__iexact=last_name,
                    first_name__iexact=first_name,
                    date_of_birth=parse_dob(dob),
                ).order_by("id")
                if middle_name:
                    same_person = same_person.filter(middle_name__iexact=middle_name)
                if used_placeholder:
                    student = same_person.first()
                else:
                    placeholder_student = same_person.filter(lrn__startswith="0").first()
                    if placeholder_student:
                        student = placeholder_student
                        student.lrn = lrn
                        upgraded_lrn = True
                        placeholders_upgraded += 1
                    else:
                        known = same_person.first()
                        if known:
                            student = known
                            student.lrn = lrn
                            upgraded_lrn = True
                            merged_duplicates += 1
            if student:
                changed = []
                if upgraded_lrn:
                    changed.append("lrn")
                for field, value in provided.items():
                    if value in (None, ""):
                        if not (is_graduated_row and field in ("shs_grade", "college_year")):
                            continue
                    if getattr(student, field, None) != value:
                        setattr(student, field, value)
                        changed.append(field)
                if changed:
                    student.save(update_fields=changed)
                updated_count += 1
            else:
                student = Student.objects.create(
                    lrn=lrn,
                    **{k: v for k, v in provided.items() if v not in (None, "")},
                )
                created_count += 1
            seen_students[person_key] = student

            if tuition_fee is not None and not is_graduated_row:
                if tuition_paid_amount > tuition_fee:
                    warnings.append("Row %d: amount paid (%s) is more than the tuition fee (%s) - excess not recorded." %
                                    (row_num, tuition_paid_amount, tuition_fee))
                    tuition_paid_amount = tuition_fee
                year_rows = TuitionPayment.objects.filter(student=student, school_year=row_school_year)
                year_paid = year_rows.aggregate(_s=Sum("amount"))["_s"] or Decimal("0")
                other_years_paid = (
                    TuitionPayment.objects.filter(student=student)
                    .exclude(school_year=row_school_year)
                    .aggregate(_s=Sum("amount"))["_s"] or Decimal("0")
                )
                effective_year_paid = tuition_paid_amount if tuition_paid_amount > 0 else year_paid
                student.custom_tuition_fee = tuition_fee
                student.tuition_balance = max(Decimal("0"), tuition_fee - other_years_paid - effective_year_paid)
                student.save(update_fields=["custom_tuition_fee", "tuition_balance"])
                if tuition_paid_amount > 0:
                    existing = (
                        TuitionPayment.objects.filter(student=student, school_year=row_school_year)
                        .order_by("-id").first()
                    )
                    if existing:
                        existing.amount = tuition_paid_amount
                        existing.notes = "Enrollment import (updated)"
                        existing.save(update_fields=["amount", "notes"])
                    else:
                        TuitionPayment.objects.create(
                            student=student, school_year=row_school_year,
                            amount=tuition_paid_amount, method=tuition_method,
                            payment_method=tuition_method, payment_date=timezone.localdate(),
                            notes="Enrollment import", remarks="Initial payment from enrollment import",
                        )
        except Exception as exc:
            errors.append("Row %d: %s" % (row_num, str(exc)))
        finally:
            if progress is not None:
                progress["done"] = min(progress.get("total", total), progress.get("done", 0) + 1)

    return {
        "success": True,
        "message": "Successfully processed %d students" % (created_count + updated_count),
        "created_count": created_count,
        "updated_count": updated_count,
        "skipped_count": skipped_count,
        "total_rows_processed": len(records),
        "sections_created": sections_created,
        "sections_updated": sections_updated,
        "detected_columns": {},
        "rows_with_section": rows_with_section,
        "rows_placed_by_strand": rows_placed_by_file,
        "rows_with_placeholder_lrn": placeholder_lrns,
        "placeholders_upgraded": placeholders_upgraded,
        "rows_merged_duplicates": merged_duplicates,
        "rows_without_section": rows_without_section,
        "unmapped_strands": unmapped_strands,
        "strands_inherited_from_section": strands_inherited,
        "warnings": warnings[:20],
        "errors": errors[:20],
    }
