"""Validation of student and concession input (Week 3, task 1 and task 4).

Nothing is coerced silently: bad input raises ValidationError with a message
that names the row/field and the value. Loaders and commands validate
everything first and change state only when every check passes.

CSV columns follow the *proposed* shared Student contract (student_id, name,
grade, section, admission_date, sibling_group_id, category,
prior_year_percentage, status). The official student CSV has not been supplied,
so headers must be re-checked against it. Optional columns: date_of_birth,
withdrawal_date. Several categories in one cell are separated by "|".
"""

import csv
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from src.students import Category, Student, StudentRegistry, StudentStatus

REQUIRED_COLUMNS = ("student_id", "name", "grade", "section", "admission_date",
                    "sibling_group_id", "category", "prior_year_percentage", "status")
OPTIONAL_COLUMNS = ("date_of_birth", "withdrawal_date")
NO_CATEGORY = {"", "GENERAL", "NONE"}
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class ValidationError(ValueError):
    """Invalid input. `problems` lists every message when several were found."""

    def __init__(self, problems):
        self.problems = [problems] if isinstance(problems, str) else list(problems)
        super().__init__("; ".join(self.problems))


# ---------------------------------------------------------------- field parsers

def parse_iso_date(text, field="date"):
    """Strict YYYY-MM-DD only (no 20260410, no 10/04/2026)."""
    if isinstance(text, date):
        return text
    value = (text or "").strip() if isinstance(text, str) else None
    if value is None or not _ISO_DATE.match(value):
        raise ValidationError(f"{field}: {text!r} is not an ISO date (YYYY-MM-DD)")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValidationError(f"{field}: {text!r} is not a real calendar date") from None


def parse_percentage(text, field="prior_year_percentage"):
    """Decimal between 0 and 100 inclusive; blank is not accepted here."""
    if isinstance(text, Decimal):
        value = text
    elif isinstance(text, str) and text.strip():
        try:
            value = Decimal(text.strip())
        except InvalidOperation:
            raise ValidationError(f"{field}: {text!r} is not a number") from None
    else:
        raise ValidationError(f"{field}: a numeric string or Decimal is required, got {text!r}")
    if not value.is_finite():
        raise ValidationError(f"{field}: {text!r} is not a finite number")
    if not Decimal("0") <= value <= Decimal("100"):
        raise ValidationError(f"{field}: {text!r} is outside 0-100")
    return value


def parse_categories(text, field="category"):
    """frozenset of Category. Blank, GENERAL and NONE mean no category."""
    if isinstance(text, Category):
        return frozenset([text])
    raw = (text or "").strip() if isinstance(text, str) else None
    if raw is None:
        raise ValidationError(f"{field}: expected text, got {text!r}")
    if raw.upper() in NO_CATEGORY:
        return frozenset()
    found = set()
    for part in raw.split("|"):
        name = part.strip().upper()
        try:
            found.add(Category(name))
        except ValueError:
            valid = ", ".join(c.value for c in Category)
            raise ValidationError(f"{field}: unknown category {part.strip()!r} (valid: {valid})") from None
    return frozenset(found)


def parse_status(text, field="status"):
    name = (text or "").strip().upper() if isinstance(text, str) else None
    try:
        return StudentStatus(name)
    except ValueError:
        valid = ", ".join(s.value for s in StudentStatus)
        raise ValidationError(f"{field}: unknown status {text!r} (valid: {valid})") from None


# ------------------------------------------------------------------- one record

def validate_student_row(row, known_grades, known_group_ids=None):
    """Build a Student from one raw CSV-style mapping, or raise ValidationError.

    Every problem in the row is reported together.
    """
    problems = []

    def field(name, parser=None, optional=False):
        raw = row.get(name)
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            if not optional:
                problems.append(f"{name}: required value is missing")
            return None
        if parser is None:
            return raw.strip()
        try:
            return parser(raw, name)
        except ValidationError as exc:
            problems.extend(exc.problems)
            return None

    student_id = field("student_id")
    name = field("name")
    grade = field("grade")
    section = field("section")
    if grade is not None and grade not in known_grades:
        problems.append(f"grade: unknown grade {grade!r} (known: {', '.join(sorted(known_grades))})")
    admission = field("admission_date", parse_iso_date)
    birth = field("date_of_birth", parse_iso_date, optional=True)
    withdrawal = field("withdrawal_date", parse_iso_date, optional=True)
    group = field("sibling_group_id", optional=True)
    if group is not None and known_group_ids is not None and group not in known_group_ids:
        problems.append(f"sibling_group_id: unknown sibling group {group!r}")
    categories = field("category", parse_categories, optional=True) or frozenset()
    score = field("prior_year_percentage", parse_percentage, optional=True)
    status = field("status", parse_status)

    if problems:
        raise ValidationError(problems)
    try:
        return Student(student_id, name, grade, section, admission, group, categories,
                       score, status, birth, withdrawal)
    except ValueError as exc:  # cross-field rules, e.g. withdrawal before admission
        raise ValidationError(str(exc)) from None


# ------------------------------------------------------------------- whole file

def load_students_csv(path, known_grades, known_group_ids=None):
    """Load a student CSV into a new StudentRegistry, all-or-nothing.

    Every bad row is reported (with its line number) in one ValidationError and
    no registry is returned. Duplicate student_ids in the file are rejected.
    """
    path = Path(path)
    if not path.is_file():
        raise ValidationError(f"student CSV not found: {path}")
    known_grades = {str(g).strip() for g in known_grades}

    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        header = [h.strip() for h in (reader.fieldnames or [])]
        missing = [c for c in REQUIRED_COLUMNS if c not in header]
        if missing:
            raise ValidationError(f"missing column(s): {', '.join(missing)}; found: {', '.join(header)}")
        repeated = sorted({c for c in header if header.count(c) > 1})
        if repeated:
            raise ValidationError(f"duplicate column(s): {', '.join(repeated)}; "
                                  "each column may appear only once")
        unknown = [c for c in header if c not in REQUIRED_COLUMNS + OPTIONAL_COLUMNS]
        if unknown:
            raise ValidationError(f"unexpected column(s): {', '.join(unknown)}")
        raw_rows = list(reader)
    extra = [n for n, r in enumerate(raw_rows, start=2) if None in r]
    if extra:  # more cells than header columns: would otherwise be dropped silently
        raise ValidationError([f"line {n}: more values than header columns" for n in extra])
    rows = [{k.strip(): v for k, v in r.items()} for r in raw_rows]

    problems, students, seen = [], [], {}
    for line, row in enumerate(rows, start=2):  # line 1 is the header
        try:
            student = validate_student_row(row, known_grades, known_group_ids)
        except ValidationError as exc:
            problems.extend(f"line {line}: {p}" for p in exc.problems)
            continue
        if student.student_id in seen:
            problems.append(f"line {line}: duplicate student_id {student.student_id!r} "
                            f"(first seen on line {seen[student.student_id]})")
            continue
        seen[student.student_id] = line
        students.append(student)
    if problems:
        raise ValidationError(problems)
    if not students:
        raise ValidationError("student CSV has no data rows")
    return StudentRegistry(students)


def singleton_groups(registry):
    """Sibling groups with a single member ever recorded (likely a data error)."""
    return sorted(g for g in registry.group_ids() if len(registry.group_members(g)) == 1)


# -------------------------------------------------------------- command inputs

def validate_concession_command(registry, fields):
    """Validate the enrollment/concession part of a command, without side effects.

    `fields` is a mapping of raw strings: student_id, as_of_date (required);
    category and prior_year_percentage (optional overrides to check, not apply).
    Returns the parsed values. Raises ValidationError listing every problem.
    """
    problems, parsed = [], {}
    student_id = (fields.get("student_id") or "").strip()
    if not student_id:
        problems.append("student_id: required value is missing")
    elif student_id not in registry:
        problems.append(f"student_id: unknown student {student_id!r}")
    else:
        parsed["student_id"] = student_id
    for name, parser in (("as_of_date", parse_iso_date), ("category", parse_categories),
                         ("prior_year_percentage", parse_percentage)):
        raw = fields.get(name)
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            if name == "as_of_date":
                problems.append("as_of_date: required value is missing")
            continue
        try:
            parsed[name] = parser(raw, name)
        except ValidationError as exc:
            problems.extend(exc.problems)
    if not problems and "as_of_date" in parsed:
        try:
            registry.sibling_rank(parsed["student_id"], parsed["as_of_date"])
        except ValueError as exc:
            problems.append(f"as_of_date: {exc}")
    if problems:
        raise ValidationError(problems)
    return parsed
