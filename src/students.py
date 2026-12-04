"""Student enrollment records, validation and sibling ranking (BR-02)."""

from dataclasses import dataclass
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
        """Admitted on or before the date and not yet withdrawn."""
        if self.admission_date > as_of_date:
            return False
        return self.withdrawal_date is None or self.withdrawal_date > as_of_date


class StudentRegistry:
    """In-memory enrollment records, keyed by student_id."""

    def __init__(self, students=()):
        self._students = {}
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
