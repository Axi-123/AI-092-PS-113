"""Unit and acceptance tests for src/fees.py (including V01, V07, BR-08, BR-12)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from src.fees import (
    ADMISSION_FEE,
    ProrationCalendar,
    UnknownGradeError,
    annual_fee_breakdown,
    calculate_annual_fee,
    calculate_mid_year_fee,
    get_fee_card,
    load_fee_cards_csv,
)
from src.models import ConcessionResult, FeeStructure, PlanType, Student

DATA_CSV = Path(__file__).resolve().parents[1] / "data" / "fee_cards.csv"


def _sample_fee_card() -> FeeStructure:
    return FeeStructure(
        grade="6",
        tuition="60000.00",
        development="10000.00",
        lab="4000.00",
        activity="3500.00",
        exam="2500.00",
    )


def test_load_fee_cards_csv_and_unknown_grade_error() -> None:
    cards = load_fee_cards_csv(DATA_CSV)
    assert "6" in cards
    assert cards["6"].tuition == Decimal("60000.00")
    assert cards["6"].non_tuition_total == Decimal("20000.00")

    with pytest.raises(UnknownGradeError, match="Unknown grade '99'"):
        get_fee_card(cards, "99")


def test_v01_annual_vs_term_same_concession_basis() -> None:
    """V01: ANNUAL applies 3% discount to post-concession net_tuition; TERM does not.

    Precedence (BR-12):
    1. Gross tuition = 60,000.00
    2. Ashwin concession combined_rate = 20% -> net_tuition = 48,000.00
    3. ANNUAL plan applies 3% of net_tuition (48,000 * 0.03 = 1,440.00), reducing
       payable tuition to 46,560.00. TERM plan applies 0.00 plan_discount.
    4. Non-tuition heads (10,000 + 4,000 + 3,500 + 2,500 = 20,000.00) are untouched by
       concessions or the 3% tuition plan discount.
    5. Final annual_total: ANNUAL = 66,560.00 vs TERM = 68,000.00 (exact 1,440.00 diff).
    """
    card = _sample_fee_card()
    concession = ConcessionResult(
        student_id="STU-001",
        category_rate=Decimal("0.10"),
        sibling_rate=Decimal("0.10"),
        combined_rate=Decimal("0.20"),
    )

    annual_res = annual_fee_breakdown("STU-001", card, concession, PlanType.ANNUAL)
    term_res = annual_fee_breakdown("STU-001", card, concession, PlanType.TERM)

    assert annual_res.net_tuition == Decimal("48000.00")
    assert term_res.net_tuition == Decimal("48000.00")

    assert annual_res.plan_discount == Decimal("1440.00")
    assert term_res.plan_discount == Decimal("0.00")

    assert annual_res.non_tuition_total == Decimal("20000.00")
    assert term_res.non_tuition_total == Decimal("20000.00")

    assert annual_res.annual_total == Decimal("66560.00")
    assert term_res.annual_total == Decimal("68000.00")
    assert term_res.annual_total - annual_res.annual_total == Decimal("1440.00")


def test_accepts_ashwin_dict_concession_result() -> None:
    card = _sample_fee_card()
    ashwin_payload = {
        "student_id": "STU-002",
        "category_rate": "0.15",
        "sibling_rate": "0.05",
        "combined_rate": "0.20",
        "net_tuition": "48000.00",
    }
    res = calculate_annual_fee("STU-002", card, ashwin_payload, PlanType.ANNUAL)
    assert res.net_tuition == Decimal("48000.00")
    assert res.plan_discount == Decimal("1440.00")
    assert res.annual_total == Decimal("66560.00")


def test_v07_midyear_admission_day_15_vs_day_16_prorating() -> None:
    """V07: Admission on 15th counts current month; on 16th starts next month.

    Using 12-month academic year (Apr 2026 - Mar 2027) and Grade 6 card:
    - Tuition 60,000 -> 5,000/month
    - Lab 4,000, Activity 3,500, Exam 2,500 (other pro-rated heads = 10,000 -> pro-rated)
    - Development 10,000 (NOT pro-rated)
    - Admission fee 10,000 (fixed, NOT pro-rated)
    - 2026-07-15 -> Jul..Mar = 9/12 months
    - 2026-07-16 -> Aug..Mar = 8/12 months
    """
    card = _sample_fee_card()
    stu_15 = Student(
        student_id="STU-15",
        name="Aarav",
        grade="6",
        section="A",
        admission_date=date(2026, 7, 15),
    )
    stu_16 = Student(
        student_id="STU-16",
        name="Diya",
        grade="6",
        section="A",
        admission_date=date(2026, 7, 16),
    )

    fee_15 = calculate_mid_year_fee(
        stu_15, card, plan=PlanType.TERM, academic_year=2026
    )
    fee_16 = calculate_mid_year_fee(
        stu_16, card, plan=PlanType.TERM, academic_year=2026
    )

    assert fee_15.included_start_month == (2026, 7)
    assert fee_15.proration_months == 9
    assert fee_15.tuition_before_discount == Decimal("45000.00")  # 60000 * 9/12
    assert fee_15.head_breakdown["development"] == Decimal("10000.00")  # not pro-rated
    assert fee_15.head_breakdown["admission_fee"] == ADMISSION_FEE
    assert fee_15.head_breakdown["lab"] == Decimal("3000.00")  # 4000 * 9/12
    assert fee_15.head_breakdown["activity"] == Decimal("2625.00")  # 3500 * 9/12
    assert fee_15.head_breakdown["exam"] == Decimal("1875.00")  # 2500 * 9/12
    assert fee_15.non_tuition_total == Decimal("27500.00")
    assert fee_15.annual_total == Decimal("72500.00")

    assert fee_16.included_start_month == (2026, 8)
    assert fee_16.proration_months == 8
    assert fee_16.tuition_before_discount == Decimal("40000.00")  # 60000 * 8/12
    assert fee_16.head_breakdown["development"] == Decimal("10000.00")  # not pro-rated
    assert fee_16.head_breakdown["admission_fee"] == ADMISSION_FEE
    assert fee_16.head_breakdown["lab"] == Decimal("2666.67")  # 4000 * 8/12
    assert fee_16.head_breakdown["activity"] == Decimal("2333.33")  # 3500 * 8/12
    assert fee_16.head_breakdown["exam"] == Decimal("1666.67")  # 2500 * 8/12


def test_midyear_billing_10_calendar_option() -> None:
    card = _sample_fee_card()
    res = calculate_mid_year_fee(
        "STU-B10",
        card,
        admission_date="2026-08-15",
        academic_year=2026,
        calendar=ProrationCalendar.BILLING_10,
        include_admission_fee=False,
    )
    # Aug..Jan = 6/10 months
    assert res.proration_months == 6
    assert res.total_calendar_months == 10
    assert res.tuition_before_discount == Decimal("36000.00")


def test_rejects_binary_float_inputs() -> None:
    with pytest.raises(TypeError, match="binary float is not allowed"):
        FeeStructure(
            grade="1",
            tuition=48000.0,  # type: ignore[arg-type]
            development="8000",
            lab="2000",
            activity="3000",
            exam="2000",
        )
