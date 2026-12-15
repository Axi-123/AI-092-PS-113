"""Student enrollment records, validation and sibling ranking (BR-02)."""

from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from enum import Enum


class Category(Enum):
    STAFF_WARD = "STAFF_WARD"
    MERIT = "MERIT"
    EWS = "EWS"


class StudentStatus(Enum):
    ACTIVE = "ACTIVE"
    WITHDRAWN = "WITHDRAWN"


@dataclass(frozen=True)
class Student:
    student_id: str
    name: str
    grade: str
    section: str
    admission_date: date
    sibling_group_id: str | None = None
    categories: frozenset = frozenset()
    prior_year_percentage: Decimal | None = None
    status: StudentStatus = StudentStatus.ACTIVE
    date_of_birth: date | None = None
    withdrawal_date: date | None = None

    def __post_init__(self):
        for field in ("student_id", "name", "grade", "section"):
            value = getattr(self, field)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field} is required")
        if not isinstance(self.admission_date, date):
            raise ValueError("admission_date must be a date")
        if not isinstance(self.status, StudentStatus):
            raise ValueError("status must be a StudentStatus")
        if not all(isinstance(c, Category) for c in self.categories):
            raise ValueError("categories must contain only Category values")
        object.__setattr__(self, "categories", frozenset(self.categories))

        score = self.prior_year_percentage
        if score is not None:
            if not isinstance(score, Decimal) or not score.is_finite():
                raise ValueError("prior_year_percentage must be a Decimal")
            if not Decimal("0") <= score <= Decimal("100"):
                raise ValueError("prior_year_percentage must be between 0 and 100")

        if self.withdrawal_date is not None:
            if self.status is not StudentStatus.WITHDRAWN:
                raise ValueError("withdrawal_date requires WITHDRAWN status")
            if self.withdrawal_date < self.admission_date:
                raise ValueError("withdrawal_date cannot precede admission_date")
        elif self.status is StudentStatus.WITHDRAWN:
            raise ValueError("WITHDRAWN status requires withdrawal_date")

    def is_enrolled_on(self, as_of_date):
        """Admitted on or before the date and not withdrawn before it.

        A student withdrawing on a due date is still counted for that
        installment, so re-ranking starts from the next one (BR-02).
        """
        if self.admission_date > as_of_date:
            return False
        return self.withdrawal_date is None or self.withdrawal_date >= as_of_date

    def status_on(self, as_of_date):
        """NOT_ENROLLED before admission, WITHDRAWN after the withdrawal date."""
        if self.admission_date > as_of_date:
            return "NOT_ENROLLED"
        return "ACTIVE" if self.is_enrolled_on(as_of_date) else "WITHDRAWN"


class StudentRegistry:
    """In-memory enrollment records, keyed by student_id."""

    def __init__(self, students=()):
        self._students = {}
        self.withdrawal_log = []  # (student_id, withdrawal_date); history is kept
        for student in students:
            self.add(student)

    def add(self, student):
        if student.student_id in self._students:
            raise ValueError(f"duplicate student_id: {student.student_id}")
        self._students[student.student_id] = student

    def get(self, student_id):
        if student_id not in self._students:
            raise KeyError(f"unknown student_id: {student_id}")
        return self._students[student_id]

    def __contains__(self, student_id):
        return student_id in self._students

    def students(self):
        """All records, in student_id order."""
        return [self._students[key] for key in sorted(self._students)]

    def group_ids(self):
        return {s.sibling_group_id for s in self._students.values()
                if s.sibling_group_id is not None}

    def group_members(self, group_id):
        """Every record ever linked to the group, withdrawn ones included."""
        return [s for s in self.students() if s.sibling_group_id == group_id]

    def withdraw(self, student_id, withdrawal_date):
        """Record a withdrawal without deleting the student's history.

        Repeating the same event is a no-op; a different date is rejected.
        State is unchanged when an error is raised.
        """
        student = self.get(student_id)
        if student.status is StudentStatus.WITHDRAWN:
            if student.withdrawal_date == withdrawal_date:
                return student
            raise ValueError(
                f"{student_id} already withdrew on {student.withdrawal_date}")
        updated = replace(student, status=StudentStatus.WITHDRAWN,
                          withdrawal_date=withdrawal_date)  # validates dates
        self._students[student_id] = updated
        self.withdrawal_log.append((student_id, withdrawal_date))
        return updated

    def status_on(self, student_id, as_of_date):
        return self.get(student_id).status_on(as_of_date)

    def enrolled_siblings(self, student_id, as_of_date):
        """Enrolled members of the student's sibling group, eldest first.

        Order: date of birth (only if every member has one), then admission
        date, then student_id. See docs/week2-ashwin-notes.md.
        """
        student = self.get(student_id)
        if not student.is_enrolled_on(as_of_date):
            raise ValueError(f"{student_id} is not enrolled on {as_of_date}")
        if student.sibling_group_id is None:
            return [student]

        members = [
            s for s in self._students.values()
            if s.sibling_group_id == student.sibling_group_id
            and s.is_enrolled_on(as_of_date)
        ]
        use_birth_date = all(s.date_of_birth is not None for s in members)
        return sorted(
            members,
            key=lambda s: (
                s.date_of_birth if use_birth_date else s.admission_date,
                s.admission_date,
                s.student_id,
            ),
        )

    def sibling_rank(self, student_id, as_of_date):
        """1 for the eldest enrolled child, 2 for the second, and so on."""
        siblings = self.enrolled_siblings(student_id, as_of_date)
        return [s.student_id for s in siblings].index(student_id) + 1


def from_shared_student(model, date_of_birth=None):
    """Adapter from the shared src.models.Student contract.

    The shared model keeps one category string ("GENERAL" means none) and a
    status string; this module uses enums and a set of categories.
    """
    category = str(model.category).strip().upper()
    categories = frozenset()
    if category not in ("", "GENERAL", "NONE"):
        try:
            categories = frozenset([Category(category)])
        except ValueError:
            raise ValueError(f"unknown category: {model.category!r}") from None
    try:
        status = StudentStatus(str(model.status).strip().upper())
    except ValueError:
        raise ValueError(f"unknown status: {model.status!r}") from None
    withdrawal = None
    if status is StudentStatus.WITHDRAWN:
        raise ValueError("shared Student has no withdrawal_date; use registry.withdraw()")
    return Student(model.student_id, model.name, model.grade, model.section,
                   model.admission_date, model.sibling_group_id, categories,
                   model.prior_year_percentage, status, date_of_birth, withdrawal)
