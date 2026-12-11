"""Unit and acceptance tests for src/installments.py (V02, V03, V08, BR-01)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from src.fees import annual_fee_breakdown, calculate_mid_year_fee
from src.installments import (
    PlanChangeError,
    change_payment_plan,
    generate_installment_schedule,
    serialize_schedule_for_payments,
)
from src.models import ConcessionResult, FeeStructure, InstallmentStatus, PlanType


def _sample_card() -> FeeStructure:
    return FeeStructure(
        grade="6",
        tuition="60000.00",
        development="10000.00",
        lab="4000.00",
        activity="3500.00",
        exam="2500.00",
    )


def test_v02_term_40_30_30_and_due_dates() -> None:
    """V02: TERM creates 3 installments (40/30/30) on 10 Apr, 10 Aug, 10 Dec."""
    card = _sample_card()
    concession = ConcessionResult(student_id="STU-V02", combined_rate=Decimal("0.20"))
    calc = annual_fee_breakdown("STU-V02", card, concession, PlanType.TERM)
    # net_tuition = 48,000.00, non_tuition = 20,000.00, annual_total = 68,000.00
    schedule = generate_installment_schedule(calc, PlanType.TERM, academic_year=2026)

    assert len(schedule) == 3
    assert [inst.due_date for inst in schedule] == [
        date(2026, 4, 10),
        date(2026, 8, 10),
        date(2026, 12, 10),
    ]

    # 40% / 30% / 30% of tuition (48,000) and other heads (20,000)
    assert [inst.tuition_due for inst in schedule] == [
        Decimal("19200.00"),
        Decimal("14400.00"),
        Decimal("14400.00"),
    ]
    assert [inst.other_heads_due for inst in schedule] == [
        Decimal("8000.00"),
        Decimal("6000.00"),
        Decimal("6000.00"),
    ]
    assert [inst.total_due for inst in schedule] == [
        Decimal("27200.00"),
        Decimal("20400.00"),
        Decimal("20400.00"),
    ]
    assert sum(inst.total_due for inst in schedule) == calc.annual_total


def test_v03_monthly_not_divisible_by_10_january_absorbs_residue() -> None:
    """V03: MONTHLY produces 10 installments Apr-Jan; Apr-Dec equal, Jan absorbs residue."""
    card = FeeStructure(
        grade="X",
        tuition="33333.33",
        development="10000.07",
        lab="0.00",
        activity="0.00",
        exam="0.00",
    )
    calc = annual_fee_breakdown("STU-V03", card, None, PlanType.MONTHLY)
    schedule = generate_installment_schedule(calc, PlanType.MONTHLY, academic_year=2026)

    assert len(schedule) == 10
    assert schedule[0].due_date == date(2026, 4, 10)
    assert schedule[-2].due_date == date(2026, 12, 10)
    assert schedule[-1].due_date == date(2027, 1, 10)

    apr_to_dec = schedule[:9]
    jan = schedule[9]

    # All Apr-Dec installments are strictly identical
    assert len({inst.tuition_due for inst in apr_to_dec}) == 1
    assert len({inst.other_heads_due for inst in apr_to_dec}) == 1
    assert len({inst.total_due for inst in apr_to_dec}) == 1

    assert apr_to_dec[0].tuition_due == Decimal("3333.33")
    assert jan.tuition_due == Decimal("3333.36")

    assert apr_to_dec[0].other_heads_due == Decimal("1000.01")
    assert jan.other_heads_due == Decimal("999.98")

    # Exact sums preserved without float drift
    assert sum(i.tuition_due for i in schedule) == Decimal("33333.33")
    assert sum(i.other_heads_due for i in schedule) == Decimal("10000.07")
    assert sum(i.total_due for i in schedule) == calc.annual_total


def test_v08_plan_change_before_vs_on_or_after_first_due_date() -> None:
    """V08: Plan change is allowed before 10 Apr and rejected on/after 10 Apr."""
    card = _sample_card()
    concession = ConcessionResult(student_id="STU-V08", combined_rate=Decimal("0.10"))
    term_fee = annual_fee_breakdown("STU-V08", card, concession, PlanType.TERM)
    term_schedule = generate_installment_schedule(term_fee, PlanType.TERM, academic_year=2026)

    # On first due date (2026-04-10) -> rejected
    with pytest.raises(PlanChangeError, match="not before the first due date"):
        change_payment_plan(
            "STU-V08",
            card,
            concession,
            term_schedule,
            PlanType.ANNUAL,
            as_of_date="2026-04-10",
            academic_year=2026,
        )

    # After first due date (2026-04-11) -> rejected
    with pytest.raises(PlanChangeError, match="not before the first due date"):
        change_payment_plan(
            "STU-V08",
            card,
            concession,
            term_schedule,
            PlanType.MONTHLY,
            as_of_date=date(2026, 4, 11),
            academic_year=2026,
        )

    # Strictly before first due date (2026-04-09) -> allowed, applies 3% ANNUAL discount
    new_fee, new_schedule = change_payment_plan(
        "STU-V08",
        card,
        concession,
        term_schedule,
        PlanType.ANNUAL,
        as_of_date="2026-04-09",
        academic_year=2026,
    )
    assert new_fee.plan == PlanType.ANNUAL
    assert new_fee.net_tuition == Decimal("54000.00")
    assert new_fee.plan_discount == Decimal("1620.00")
    assert len(new_schedule) == 1
    assert new_schedule[0].total_due == new_fee.annual_total


def test_midyear_monthly_schedule_reconciles_to_annual_total() -> None:
    card = _sample_card()
    mid_fee = calculate_mid_year_fee(
        "STU-MID",
        card,
        admission_date="2026-08-15",
        plan=PlanType.MONTHLY,
        academic_year=2026,
    )
    schedule = generate_installment_schedule(mid_fee, academic_year=2026)
    # Aug..Jan = 6 billing installments
    assert len(schedule) == 6
    assert schedule[0].due_date == date(2026, 8, 10)
    assert schedule[-1].due_date == date(2027, 1, 10)
    assert sum(inst.total_due for inst in schedule) == mid_fee.annual_total


def test_serialize_schedule_uses_explicit_as_of_date() -> None:
    card = _sample_card()
    calc = annual_fee_breakdown("STU-EXP", card, None, PlanType.TERM)
    schedule = generate_installment_schedule(calc, PlanType.TERM, academic_year=2026)

    before_first = serialize_schedule_for_payments(schedule, as_of_date="2026-04-10")
    assert all(row["status"] == InstallmentStatus.PENDING.value for row in before_first)

    after_first = serialize_schedule_for_payments(schedule, as_of_date="2026-04-15")
    assert after_first[0]["status"] == InstallmentStatus.OVERDUE.value
    assert after_first[1]["status"] == InstallmentStatus.PENDING.value
