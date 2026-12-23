"""Task 1 (student validation / CSV loader) and task 4 (command validation)."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from src.fees import load_fee_cards_csv
from src.students import Category, Student, StudentRegistry, from_shared_student
from src.models import Student as SharedStudent
from src.validation import (ValidationError, load_students_csv, singleton_groups,
                            validate_concession_command, validate_student_row)

ROOT = Path(__file__).resolve().parents[1]
GRADES = set(load_fee_cards_csv(ROOT / "data/fee_cards.csv"))
HEADER = ("student_id,name,grade,section,admission_date,sibling_group_id,"
          "category,prior_year_percentage,status\n")
GOOD = "S1,Asha,6,A,2020-04-01,G1,,,ACTIVE\n"


def write(tmp_path, *lines, header=HEADER):
    path = tmp_path / "students.csv"
    path.write_text(header + "".join(lines), encoding="utf-8")
    return path


def row(**overrides):
    base = dict(student_id="S1", name="Asha", grade="6", section="A",
                admission_date="2020-04-01", sibling_group_id="G1", category="",
                prior_year_percentage="", status="ACTIVE")
    base.update(overrides)
    return base


def test_demo_fixture_loads_and_ranks():
    registry = load_students_csv(ROOT / "data/students_synthetic_demo.csv", GRADES)
    assert len(registry.students()) == 7
    assert registry.sibling_rank("D003", date(2026, 4, 10)) == 3
    assert registry.sibling_rank("D007", date(2026, 4, 10)) == 1


def test_val_good_file_loads(tmp_path):
    assert len(load_students_csv(write(tmp_path, GOOD), GRADES).students()) == 1


@pytest.mark.parametrize("overrides, text", [
    ({"student_id": ""}, "student_id: required"),               # missing field
    ({"name": "  "}, "name: required"),
    ({"grade": "13"}, "unknown grade '13'"),                    # unknown grade
    ({"admission_date": "2020-13-01"}, "not a real calendar date"),   # malformed date
    ({"admission_date": "01/04/2020"}, "not an ISO date"),
    ({"admission_date": "20200401"}, "not an ISO date"),
    ({"prior_year_percentage": "100.5"}, "outside 0-100"),      # merit range
    ({"prior_year_percentage": "-1"}, "outside 0-100"),
    ({"prior_year_percentage": "abc"}, "not a number"),
    ({"prior_year_percentage": "NaN"}, "not a finite number"),
    ({"category": "SCHOLAR"}, "unknown category 'SCHOLAR'"),
    ({"status": "LEFT"}, "unknown status"),
    ({"sibling_group_id": "G9"}, "unknown sibling group 'G9'"),
])
def test_val_row_rejections(overrides, text):
    with pytest.raises(ValidationError, match=text):
        validate_student_row(row(**overrides), GRADES, known_group_ids={"G1"})


def test_val_row_reports_every_problem():
    with pytest.raises(ValidationError) as caught:
        validate_student_row(row(grade="99", admission_date="x", status="?"), GRADES)
    assert len(caught.value.problems) == 3


def test_val_row_accepts_boundaries_and_categories():
    ok = validate_student_row(row(prior_year_percentage="90", category="merit|ews"), GRADES)
    assert ok.prior_year_percentage == Decimal("90")
    assert ok.categories == {Category.MERIT, Category.EWS}
    assert validate_student_row(row(prior_year_percentage="0", category="GENERAL"), GRADES).categories == frozenset()


def test_val_duplicate_id_and_all_errors_reported_with_lines(tmp_path):
    path = write(tmp_path, GOOD, GOOD, "S2,B,99,A,2020-04-01,G1,,,ACTIVE\n")
    with pytest.raises(ValidationError) as caught:
        load_students_csv(path, GRADES)
    messages = caught.value.problems
    assert any(m.startswith("line 3: duplicate student_id 'S1'") for m in messages)
    assert any(m.startswith("line 4:") and "unknown grade" in m for m in messages)


def test_val_rejected_file_returns_no_registry(tmp_path):
    registry = StudentRegistry()
    with pytest.raises(ValidationError):
        registry = load_students_csv(write(tmp_path, GOOD, "S2,B,99,A,2020-04-01,G1,,,ACTIVE\n"), GRADES)
    assert registry.students() == []  # nothing partially loaded


def test_val_header_problems(tmp_path):
    with pytest.raises(ValidationError, match="missing column"):
        load_students_csv(write(tmp_path, header="student_id,name\n"), GRADES)
    with pytest.raises(ValidationError, match="unexpected column"):
        load_students_csv(write(tmp_path, header=HEADER.strip() + ",extra\n"), GRADES)
    with pytest.raises(ValidationError, match="no data rows"):
        load_students_csv(write(tmp_path), GRADES)


def test_val_duplicate_column_header_is_rejected(tmp_path):
    path = write(tmp_path, "S1,Asha,9,A,2020-04-01,G1,,,ACTIVE,1\n", header=HEADER.strip() + ",grade\n")
    with pytest.raises(ValidationError, match="duplicate column.*grade"):
        load_students_csv(path, GRADES)


def test_val_duplicate_column_after_trimming_is_rejected(tmp_path):
    path = write(tmp_path, "S1,Asha,9,A,2020-04-01,G1,,,ACTIVE,1\n", header=HEADER.strip() + ", grade\n")
    with pytest.raises(ValidationError, match="duplicate column"):
        load_students_csv(path, GRADES)


def test_val_row_with_extra_values_is_rejected(tmp_path):
    with pytest.raises(ValidationError, match="line 2: more values than header"):
        load_students_csv(write(tmp_path, GOOD.strip() + ",oops\n"), GRADES)


def test_val_independent_families_do_not_share_rank(tmp_path):
    path = write(tmp_path, "A1,A,6,A,2018-04-01,F1,,,ACTIVE\n", "A2,A,6,A,2019-04-01,F1,,,ACTIVE\n",
                 "B1,B,6,A,2020-04-01,F2,,,ACTIVE\n", "N1,N,6,A,2020-04-01,,,,ACTIVE\n")
    registry = load_students_csv(path, GRADES)
    day = date(2026, 4, 10)
    assert [registry.sibling_rank(i, day) for i in ("A1", "A2", "B1", "N1")] == [1, 2, 1, 1]
    assert singleton_groups(registry) == ["F2"]


def test_val_shared_student_adapter():
    shared = SharedStudent("S1", "Asha", "6", "A", date(2020, 4, 1), "G1", "STAFF_WARD",
                           Decimal("91"), "ACTIVE")
    assert from_shared_student(shared).categories == {Category.STAFF_WARD}
    assert from_shared_student(SharedStudent("S2", "B", "6", "A", date(2020, 4, 1))).categories == frozenset()
    with pytest.raises(ValueError, match="unknown category"):
        from_shared_student(SharedStudent("S3", "C", "6", "A", date(2020, 4, 1), category="VIP"))


# ---- task 4: command validation -------------------------------------------

def registry():
    return StudentRegistry([Student("S1", "Asha", "6", "A", date(2020, 4, 1), "G1")])


@pytest.mark.parametrize("fields, text", [
    ({"student_id": "S9", "as_of_date": "2026-04-10"}, "unknown student 'S9'"),
    ({"student_id": "S1", "as_of_date": "2026-04-10", "prior_year_percentage": "9O"}, "not a number"),
    ({"student_id": "S1", "as_of_date": "2026-04-10", "prior_year_percentage": "101"}, "outside 0-100"),
    ({"student_id": "S1", "as_of_date": "2026-04-10", "category": "VIP"}, "unknown category"),
    ({"student_id": "S1", "as_of_date": "10-04-2026"}, "not an ISO date"),
    ({"student_id": "S1"}, "as_of_date: required"),
    ({"student_id": "S1", "as_of_date": "2019-01-01"}, "not enrolled"),
])
def test_val_command_rejections_leave_state_unchanged(fields, text):
    reg = registry()
    before = (reg.students(), list(reg.withdrawal_log))
    with pytest.raises(ValidationError, match=text):
        validate_concession_command(reg, fields)
    assert (reg.students(), reg.withdrawal_log) == before


def test_val_command_accepts_valid_input():
    parsed = validate_concession_command(registry(), {
        "student_id": "S1", "as_of_date": "2026-04-10", "category": "MERIT",
        "prior_year_percentage": "89.99"})
    assert parsed["as_of_date"] == date(2026, 4, 10)
    assert parsed["prior_year_percentage"] == Decimal("89.99")
