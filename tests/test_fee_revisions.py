"""Unit and acceptance tests for src/fee_revisions.py & src/integration.py (BR-11, BR-02/E04, BR-09/E07)."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from src.addons import AddOnEvent, AddOnEventType
from src.fee_revisions import (
    DuplicateRevisionError,
    FeeRevisionEvent,
    RevisionApprovalError,
    RevisionTarget,
    apply_fee_revision,
    apply_sibling_rerank_adjustment,
    calculate_refundable_term_tuition,
)
from src.fees import annual_fee_breakdown, load_fee_cards_csv
from src.installments import generate_installment_schedule
from src.integration import build_student_demand_bundle
from src.models import ConcessionResult, FeeStructure, InstallmentStatus, PlanType, Student

FEE_CSV = Path(__file__).resolve().parents[1] / "data" / "fee_cards.csv"
TRANSPORT_CSV = Path(__file__).resolve().parents[1] / "data" / "transport_rates.csv"


def _sample_term_schedule() -> tuple[FeeStructure, list]:
    card = FeeStructure(
        grade="6",
        tuition="60000.00",
        development="10000.00",
        lab="4000.00",
        activity="3500.00",
        exam="2500.00",
    )
    calc = annual_fee_breakdown("STU-REV", card, None, PlanType.TERM)
    # Term 1 (2026-04-10): 24000 tuition, 8000 other
    # Term 2 (2026-08-10): 18000 tuition, 6000 other
    # Term 3 (2026-12-10): 18000 tuition, 6000 other
    return card, generate_installment_schedule(calc, PlanType.TERM, academic_year=2026)


def test_br11_revision_zero_percent_and_ten_percent_future_only() -> None:
    """BR-11: 0% is no-op; 10% updates only future unpaid installments (due_date > effective_date)."""
    _card, sched = _sample_term_schedule()

    # 0% revision
    res_zero = apply_fee_revision(
        sched,
        FeeRevisionEvent(
            revision_id="REV-0",
            effective_date=date(2026, 6, 1),
            revision_rate=Decimal("0.00"),
        ),
    )
    assert res_zero.total_delta == Decimal("0.00")
    assert res_zero.updated_schedule == sched

    # 10% revision effective on exact Term 2 due date (2026-08-10):
    # Term 1 (past) and Term 2 (same-day due) are NOT mutated; only Term 3 (future) updates.
    res_ten = apply_fee_revision(
        sched,
        FeeRevisionEvent(
            revision_id="REV-10",
            effective_date=date(2026, 8, 10),
            revision_rate=Decimal("0.10"),
        ),
    )
    assert res_ten.applied_scope == "CURRENT_YEAR_FUTURE_INSTALLMENTS"
    assert len(res_ten.deltas) == 1
    assert res_ten.deltas[0].installment_id == sched[2].installment_id
    assert res_ten.updated_schedule[0] == sched[0]
    assert res_ten.updated_schedule[1] == sched[1]
    assert res_ten.updated_schedule[2].tuition_due == Decimal("19800.00")  # 18000 + 1800
    assert res_ten.updated_schedule[2].other_heads_due == Decimal("6600.00")  # 6000 + 600
    assert res_ten.total_delta == Decimal("2400.00")

    # Original schedule objects remain unmutated
    assert sched[2].tuition_due == Decimal("18000.00")


def test_br11_revision_above_ten_percent_requires_board_approval() -> None:
    """BR-11: 10.01% rejected without board_approved; with flag schedules next academic year."""
    _card, sched = _sample_term_schedule()

    with pytest.raises(RevisionApprovalError, match="requires board_approved=True"):
        apply_fee_revision(
            sched,
            FeeRevisionEvent(
                revision_id="REV-HIGH-UNAUTH",
                effective_date=date(2026, 7, 1),
                revision_rate=Decimal("0.1001"),
                board_approved=False,
            ),
        )

    res_approved = apply_fee_revision(
        sched,
        FeeRevisionEvent(
            revision_id="REV-HIGH-AUTH",
            effective_date=date(2026, 7, 1),
            revision_rate=Decimal("0.1001"),
            board_approved=True,
            academic_year=2026,
        ),
    )
    assert res_approved.applied_scope == "NEXT_ACADEMIC_YEAR"
    assert res_approved.scheduled_academic_year == 2027
    assert res_approved.total_delta == Decimal("0.00")
    assert res_approved.updated_schedule == sched


def test_br11_duplicate_revision_and_payment_before_revision_preserved() -> None:
    """BR-11: Duplicate revision_id rejected; pre-paid future installment is never mutated."""
    _card, sched = _sample_term_schedule()
    # Student pre-paid Term 2 early before the revision effective date
    sched_with_early_payment = [
        replace(sched[0], paid_amount=sched[0].total_due, status=InstallmentStatus.PAID),
        replace(sched[1], paid_amount=sched[1].total_due, status=InstallmentStatus.PAID),
        sched[2],
    ]

    rev = FeeRevisionEvent(
        revision_id="REV-MID-05",
        effective_date=date(2026, 6, 15),
        revision_rate=Decimal("0.05"),
        affected_heads=RevisionTarget.TUITION_ONLY,
    )
    res = apply_fee_revision(sched_with_early_payment, rev)
    # Term 2 was already paid before revision, so only Term 3 updates (tuition only)
    assert res.updated_schedule[1] == sched_with_early_payment[1]
    assert res.updated_schedule[2].tuition_due == Decimal("18900.00")  # 18000 * 1.05
    assert res.updated_schedule[2].other_heads_due == Decimal("6000.00")

    with pytest.raises(DuplicateRevisionError, match="already been applied"):
        apply_fee_revision(
            res.updated_schedule,
            rev,
            applied_revision_ids=res.applied_revision_ids,
        )


def test_e04_br02_sibling_rerank_effective_next_installment_no_retroactive_change() -> None:
    """E04 / BR-02: Eldest withdrawal reranks sibling from next unpaid installment only."""
    card = FeeStructure(
        grade="6",
        tuition="60000.00",
        development="10000.00",
        lab="4000.00",
        activity="3500.00",
        exam="2500.00",
    )
    # Initially 2nd child had 10% sibling discount -> annual net tuition 54,000
    old_conc = ConcessionResult(student_id="SIB-2", sibling_rate=Decimal("0.10"))
    old_calc = annual_fee_breakdown("SIB-2", card, old_conc, PlanType.TERM)
    base_sched = generate_installment_schedule(old_calc, PlanType.TERM, academic_year=2026)
    # Term 1 paid; Term 2 & Term 3 unpaid
    current_sched = [
        replace(base_sched[0], paid_amount=base_sched[0].total_due, status=InstallmentStatus.PAID),
        base_sched[1],
        base_sched[2],
    ]

    # Eldest withdraws on 2026-07-01 -> SIB-2 becomes eldest (0% sibling rate)
    new_conc = ConcessionResult(student_id="SIB-2", sibling_rate=Decimal("0.00"))
    rerank = apply_sibling_rerank_adjustment(
        current_sched,
        "SIB-2",
        card,
        new_conc,
        effective_date="2026-07-01",
        plan=PlanType.TERM,
        academic_year=2026,
    )

    # Term 1 untouched (21,600.00), Term 2 & Term 3 updated from 16,200.00 -> 18,000.00
    assert rerank.updated_schedule[0].tuition_due == Decimal("21600.00")
    assert rerank.updated_schedule[1].tuition_due == Decimal("18000.00")
    assert rerank.updated_schedule[2].tuition_due == Decimal("18000.00")
    assert rerank.total_tuition_delta == Decimal("3600.00")


def test_e07_br09_refundable_term_tuition_30_vs_29_day_notice() -> None:
    """E07 / BR-09: 30 days before term qualifies; 29 days fails; last term excluded."""
    _card, sched = _sample_term_schedule()
    # Suppose student pre-paid Term 2 (due 2026-08-10)
    sched_paid = [
        replace(sched[0], paid_amount=sched[0].total_due, status=InstallmentStatus.PAID),
        replace(sched[1], paid_amount=sched[1].total_due, status=InstallmentStatus.PAID),
        sched[2],
    ]

    # Exactly 30 days before 2026-08-10 is 2026-07-11
    est_30 = calculate_refundable_term_tuition(sched_paid, notice_date="2026-07-11")
    assert est_30.eligible_installment_ids == (sched[1].installment_id,)
    assert est_30.qualifying_term_tuition == Decimal("18000.00")
    assert est_30.paid_tuition_refundable == Decimal("18000.00")
    assert est_30.excluded_reasons[sched[2].installment_id] == "LAST_TERM_NO_REFUND"

    # 29 days before 2026-08-10 is 2026-07-12 -> Term 2 fails notice threshold
    est_29 = calculate_refundable_term_tuition(sched_paid, notice_date="2026-07-12")
    assert est_29.eligible_installment_ids == ()
    assert est_29.qualifying_term_tuition == Decimal("0.00")
    assert est_29.paid_tuition_refundable == Decimal("0.00")
    assert est_29.excluded_reasons[sched[1].installment_id] == "INSUFFICIENT_NOTICE_29_DAYS"


def test_integration_bundle_deterministic_and_isolated_across_students() -> None:
    """Section 8: Repeated runs produce identical output; two students stay isolated."""
    cards = load_fee_cards_csv(FEE_CSV)
    stu_a = Student("STU-A", "Ananya", "6", "A", "2026-04-01")
    stu_b = Student("STU-B", "Bhavya", "8", "B", "2026-04-01")

    events = [
        AddOnEvent("EV-A1", "STU-A", "TRANSPORT", AddOnEventType.ACTIVATE, date(2026, 4, 15), zone="B"),
        AddOnEvent("EV-A2", "STU-A", "HOSTEL", AddOnEventType.ACTIVATE, date(2026, 4, 1), room_type="SHARED"),
    ]
    revs = [
        FeeRevisionEvent("REV-W3", date(2026, 9, 1), Decimal("0.05")),
    ]

    run1 = build_student_demand_bundle(
        stu_a,
        cards,
        ConcessionResult("STU-A", category_rate=Decimal("0.10")),
        PlanType.TERM,
        addon_events=events,
        revision_events=revs,
        as_of_date="2026-04-05",
    )
    run2 = build_student_demand_bundle(
        stu_a,
        cards,
        ConcessionResult("STU-A", category_rate=Decimal("0.10")),
        PlanType.TERM,
        addon_events=events,
        revision_events=revs,
        as_of_date="2026-04-05",
    )
    bundle_b = build_student_demand_bundle(
        stu_b,
        cards,
        None,
        PlanType.MONTHLY,
        addon_events=events,
        as_of_date="2026-04-05",
    )

    assert run1.to_dict() == run2.to_dict()
    assert run1.hostel_security_deposit_held == Decimal("9000.00")
    assert bundle_b.hostel_security_deposit_held == Decimal("0.00")
    assert all(inst.add_ons_due == Decimal("0.00") for inst in bundle_b.installments)
