from datetime import date
from decimal import Decimal

import pytest

from src.students import Student, StudentRegistry, StudentStatus

AS_OF = date(2026, 4, 10)


def make(student_id="S1", **overrides):
    fields = dict(name="Test", grade="6", section="A",
                  admission_date=date(2020, 4, 1), sibling_group_id="G1")
    fields.update(overrides)
    return Student(student_id=student_id, **fields)


@pytest.mark.parametrize("overrides", [
    {"name": " "},
    {"grade": ""},
    {"admission_date": "2020-04-01"},
    {"categories": {"EWS"}},
    {"prior_year_percentage": Decimal("100.01")},
    {"prior_year_percentage": 95.0},
    {"status": StudentStatus.WITHDRAWN},
    {"withdrawal_date": date(2026, 5, 1)},
])
def test_invalid_records_are_rejected(overrides):
    with pytest.raises(ValueError):
        make(**overrides)


def test_duplicate_id_is_rejected():
    with pytest.raises(ValueError):
        StudentRegistry([make(), make()])


def test_rank_uses_birth_date_when_all_members_have_it():
    registry = StudentRegistry([
        make("S1", date_of_birth=date(2015, 1, 1), admission_date=date(2019, 4, 1)),
        make("S2", date_of_birth=date(2012, 1, 1), admission_date=date(2021, 4, 1)),
    ])
    assert registry.sibling_rank("S2", AS_OF) == 1


def test_rank_ties_break_on_student_id():
    registry = StudentRegistry([make("S2"), make("S1")])
    assert registry.sibling_rank("S1", AS_OF) == 1
    assert registry.sibling_rank("S2", AS_OF) == 2


def test_unrelated_and_future_students_are_not_counted():
    registry = StudentRegistry([
        make("S1", sibling_group_id=None),
        make("S2", sibling_group_id=None),
        make("S3"),
        make("S0", admission_date=date(2027, 4, 1)),
    ])
    assert registry.sibling_rank("S2", AS_OF) == 1
    assert registry.sibling_rank("S3", AS_OF) == 1
