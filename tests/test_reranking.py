"""Task 3: effective-dated sibling re-ranking (BR-02, E04)."""

from datetime import date
from decimal import Decimal as D

import pytest

from src.concessions import concession_timeline
from src.fees import calculate_annual_fee
from src.installments import generate_installment_schedule
from src.models import FeeStructure
from src.students import Student, StudentRegistry

TERM = [date(2026, 4, 10), date(2026, 8, 10), date(2026, 12, 10)]
CARD = FeeStructure("6", D("60000"), D("0"), D("0"), D("0"), D("0"))


def family(*ids):
    return StudentRegistry([Student(i, "Child", "6", "A", date(2018 + n, 4, 1), "G1")
                            for n, i in enumerate(ids)])


def pcts(registry, student_id, dates=TERM):
    return [int(p.sibling_pct) for _, p in concession_timeline(registry, student_id, dates)]


def test_e04_eldest_withdraws_after_term_one_reranks_from_term_two():
    reg = family("S1", "S2", "S3")
    reg.withdraw("S1", date(2026, 5, 20))
    assert pcts(reg, "S2") == [10, 0, 0]
    assert pcts(reg, "S3") == [20, 10, 10]


def test_e04_net_tuition_per_term_matches_business_rules_example():
    reg = family("S1", "S2", "S3")
    reg.withdraw("S1", date(2026, 5, 20))
    expected = {"S2": [21600, 18000, 18000], "S3": [19200, 16200, 16200]}
    for student_id, amounts in expected.items():
        timeline = concession_timeline(reg, student_id, TERM)
        terms = [D("60000") * share * (1 - profile.tuition_discount_pct / 100)
                 for (_, profile), share in zip(timeline, (D("0.4"), D("0.3"), D("0.3")))]
        assert terms == amounts


def test_e04_history_is_kept_and_earlier_charges_unchanged():
    reg = family("S1", "S2")
    before = pcts(reg, "S2")
    reg.withdraw("S1", date(2026, 9, 1))
    assert reg.get("S1").withdrawal_date == date(2026, 9, 1)  # not deleted
    assert [s.student_id for s in reg.group_members("G1")] == ["S1", "S2"]
    assert pcts(reg, "S2") == [10, 10, 0] and before == [10, 10, 10]


def test_withdrawal_on_a_due_date_changes_the_following_installment_only():
    reg = family("S1", "S2")
    reg.withdraw("S1", date(2026, 8, 10))
    assert pcts(reg, "S2") == [10, 10, 0]


def test_multiple_withdrawals_in_sequence():
    reg = family("S1", "S2", "S3")
    reg.withdraw("S1", date(2026, 5, 1))
    reg.withdraw("S2", date(2026, 9, 1))
    assert pcts(reg, "S3") == [20, 10, 0]


def test_no_siblings_never_gets_a_sibling_rate():
    reg = StudentRegistry([Student("N1", "Solo", "6", "A", date(2020, 4, 1))])
    assert pcts(reg, "N1") == [0, 0, 0]


def test_repeat_withdrawal_event_is_idempotent_and_conflict_is_rejected():
    reg = family("S1", "S2")
    reg.withdraw("S1", date(2026, 5, 1))
    reg.withdraw("S1", date(2026, 5, 1))
    assert reg.withdrawal_log == [("S1", date(2026, 5, 1))]
    with pytest.raises(ValueError, match="already withdrew"):
        reg.withdraw("S1", date(2026, 6, 1))
    assert reg.get("S1").withdrawal_date == date(2026, 5, 1)


def test_withdrawal_before_admission_or_unknown_student_leaves_state_unchanged():
    reg = family("S1", "S2")
    with pytest.raises(ValueError):
        reg.withdraw("S1", date(2010, 1, 1))
    with pytest.raises(KeyError):
        reg.withdraw("S9", date(2026, 5, 1))
    assert reg.withdrawal_log == [] and reg.get("S1").withdrawal_date is None


def test_withdrawn_student_is_not_ranked_after_leaving_and_status_is_published():
    reg = family("S1", "S2")
    reg.withdraw("S1", date(2026, 5, 1))
    assert reg.status_on("S1", date(2026, 4, 30)) == "ACTIVE"
    assert reg.status_on("S1", date(2026, 5, 2)) == "WITHDRAWN"
    with pytest.raises(ValueError, match="not enrolled"):
        reg.sibling_rank("S1", date(2026, 8, 10))


@pytest.mark.parametrize("plan, expected", [
    ("ANNUAL", [10]),
    ("TERM", [10, 0, 0]),
    ("MONTHLY", [10, 10, 10, 10, 0, 0, 0, 0, 0, 0]),  # eldest leaves 1 Aug
])
def test_rerank_follows_the_dates_of_each_plan(plan, expected):
    reg = family("S1", "S2")
    reg.withdraw("S1", date(2026, 5, 1) if plan != "MONTHLY" else date(2026, 8, 1))
    fee = calculate_annual_fee("S2", CARD, None, plan)
    dates = [i.due_date for i in generate_installment_schedule(fee, academic_year=2026)]
    if plan == "MONTHLY":
        expected = [10 if d < date(2026, 8, 1) else 0 for d in dates]
    elif plan == "TERM":
        expected = [10, 0, 0]
    assert pcts(reg, "S2", dates) == expected
