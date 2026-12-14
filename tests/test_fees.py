"""Unit and acceptance tests for src/fees.py (BR-01, BR-08, BR-12, V01, V07, E06)."""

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


def test_br01_duplicate_card_csv_and_negative_head_rejected(tmp_path: Path) -> None:
    dup_csv = tmp_path / "dup_fee_cards.csv"
    dup_csv.write_text(
        "grade,tuition,development,lab,activity,exam\n"
        "1,48000,8000,2000,3000,2000\n"
        "1,49000,8000,2000,3000,2000\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Duplicate grade '1'"):
        load_fee_cards_csv(dup_csv)

    with pytest.raises(ValueError, match="cannot be negative"):
        FeeStructure(
            grade="1",
            tuition="-100.00",
            development="8000",
            lab="2000",
            activity="3000",
            exam="2000",
        )


def test_br01_invalid_plan_rejected() -> None:
    card = _sample_fee_card()
    with pytest.raises(ValueError, match="Unknown payment plan 'WEEKLY'"):
        annual_fee_breakdown("STU-INV", card, None, "WEEKLY")


def test_v01_br01_annual_vs_term_same_concession_basis() -> None:
    """V01 / BR-01 / BR-12: ANNUAL applies 3% discount to net_tuition; TERM does not."""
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
    assert annual_res.annual_total == Decimal("66560.00")
    assert term_res.annual_total == Decimal("68000.00")


def test_br01_week3_task1_net_40000_other_10000_annual_vs_term() -> None:
    """Week 3 Task 1 check: net tuition 40000 + other 10000 -> ANNUAL 48800 (1200 disc)."""
    card = FeeStructure(
        grade="T1",
        tuition="50000.00",
        development="5000.00",
        lab="2000.00",
        activity="1500.00",
        exam="1500.00",
    )
    concession = ConcessionResult(
        student_id="STU-W3T1",
        category_rate=Decimal("0.20"),
        combined_rate=Decimal("0.20"),
    )
    annual_res = annual_fee_breakdown("STU-W3T1", card, concession, PlanType.ANNUAL)
    assert annual_res.net_tuition == Decimal("40000.00")
    assert annual_res.non_tuition_total == Decimal("10000.00")
    assert annual_res.plan_discount == Decimal("1200.00")
    assert annual_res.annual_total == Decimal("48800.00")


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


def test_br03_ews_concession_applies_to_tuition_and_50pct_other_heads() -> None:
    """BR-03 / Contract 1: EWS grants 100% tuition and 50% on standard other heads."""
    card = _sample_fee_card()
    ews_profile = {
        "student_id": "STU-EWS",
        "tuition_discount_pct": "1.00",
        "other_heads_discount_pct": "0.50",
    }
    res = annual_fee_breakdown("STU-EWS", card, ews_profile, PlanType.TERM)
    assert res.net_tuition == Decimal("0.00")
    assert res.head_breakdown["development"] == Decimal("5000.00")
    assert res.head_breakdown["lab"] == Decimal("2000.00")
    assert res.head_breakdown["activity"] == Decimal("1750.00")
    assert res.head_breakdown["exam"] == Decimal("1250.00")
    assert res.non_tuition_total == Decimal("10000.00")
    assert res.annual_total == Decimal("10000.00")


def test_v07_e06_br08_midyear_admission_day_15_vs_day_16_prorating() -> None:
    """V07 / E06 / BR-08: 15th counts current month; 16th excludes admission month (10-mo base)."""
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

    # Default Week 1 approved calendar: BILLING_10 (Apr-Jan)
    # 2026-07-15 -> Jul..Jan = 7/10 months
    assert fee_15.included_start_month == (2026, 7)
    assert fee_15.proration_months == 7
    assert fee_15.total_calendar_months == 10
    assert fee_15.tuition_before_discount == Decimal("42000.00")  # 60000 * 7/10
    assert fee_15.head_breakdown["development"] == Decimal("10000.00")
    assert fee_15.head_breakdown["admission_fee"] == ADMISSION_FEE
    assert fee_15.head_breakdown["lab"] == Decimal("2800.00")  # 4000 * 7/10
    assert fee_15.head_breakdown["activity"] == Decimal("2450.00")  # 3500 * 7/10
    assert fee_15.head_breakdown["exam"] == Decimal("1750.00")  # 2500 * 7/10
    assert fee_15.non_tuition_total == Decimal("27000.00")
    assert fee_15.annual_total == Decimal("69000.00")

    # 2026-07-16 -> Aug..Jan = 6/10 months
    assert fee_16.included_start_month == (2026, 8)
    assert fee_16.proration_months == 6
    assert fee_16.tuition_before_discount == Decimal("36000.00")  # 60000 * 6/10
    assert fee_16.head_breakdown["development"] == Decimal("10000.00")
    assert fee_16.head_breakdown["admission_fee"] == ADMISSION_FEE
    assert fee_16.head_breakdown["lab"] == Decimal("2400.00")  # 4000 * 6/10
    assert fee_16.head_breakdown["activity"] == Decimal("2100.00")  # 3500 * 6/10
    assert fee_16.head_breakdown["exam"] == Decimal("1500.00")  # 2500 * 6/10

    # docs/business-rules.md BR-08 exact scenario: Aug 16, tuition 60k, dev 15k -> 5/10 = 55k
    br08_card = FeeStructure(
        grade="BR08",
        tuition="60000.00",
        development="15000.00",
        lab="0.00",
        activity="0.00",
        exam="0.00",
    )
    br08_res = calculate_mid_year_fee(
        "STU-BR08",
        br08_card,
        admission_date="2026-08-16",
        academic_year=2026,
    )
    assert br08_res.proration_months == 5
    assert br08_res.tuition_before_discount == Decimal("30000.00")
    assert br08_res.annual_total == Decimal("55000.00")


def test_br08_midyear_first_last_eligible_and_out_of_year_dates() -> None:
    """Week 3 Task 3: first/last eligible month, 10-month 4/10 example, out-of-year errors."""
    card = _sample_fee_card()

    # First eligible month (April 15 -> 12/12 full proration + admission fee)
    first_12 = calculate_mid_year_fee(
        "STU-FIRST",
        card,
        admission_date="2026-04-15",
        academic_year=2026,
        calendar=ProrationCalendar.ACADEMIC_YEAR_12,
    )
    assert first_12.proration_months == 12
    assert first_12.tuition_before_discount == Decimal("60000.00")
    assert first_12.head_breakdown["development"] == Decimal("10000.00")
    assert first_12.head_breakdown["admission_fee"] == ADMISSION_FEE

    # Last eligible month on 12-month calendar (March 15 -> 1/12)
    last_12 = calculate_mid_year_fee(
        "STU-LAST12",
        card,
        admission_date="2027-03-15",
        academic_year=2026,
        calendar=ProrationCalendar.ACADEMIC_YEAR_12,
    )
    assert last_12.proration_months == 1
    assert last_12.tuition_before_discount == Decimal("5000.00")
    assert last_12.head_breakdown["development"] == Decimal("10000.00")

    # Guide example: 10-month denominator with 4 remaining (Oct 15 -> Oct..Jan = 4/10)
    four_of_ten = calculate_mid_year_fee(
        "STU-B10-4",
        card,
        admission_date="2026-10-15",
        academic_year=2026,
        calendar=ProrationCalendar.BILLING_10,
        include_admission_fee=False,
    )
    assert four_of_ten.proration_months == 4
    assert four_of_ten.total_calendar_months == 10
    assert four_of_ten.tuition_before_discount == Decimal("24000.00")

    # Last eligible month on 10-month calendar (Jan 15 -> 1/10)
    last_10 = calculate_mid_year_fee(
        "STU-LAST10",
        card,
        admission_date="2027-01-15",
        academic_year=2026,
        calendar=ProrationCalendar.BILLING_10,
    )
    assert last_10.proration_months == 1
    assert last_10.tuition_before_discount == Decimal("6000.00")

    # Out-of-year dates rejected cleanly
    with pytest.raises(ValueError, match="before academic year"):
        calculate_mid_year_fee(
            "STU-PRE",
            card,
            admission_date="2026-03-20",
            academic_year=2026,
        )
    with pytest.raises(ValueError, match="outside academic year"):
        calculate_mid_year_fee(
            "STU-POST12",
            card,
            admission_date="2027-03-16",
            academic_year=2026,
            calendar=ProrationCalendar.ACADEMIC_YEAR_12,
        )
    with pytest.raises(ValueError, match="outside academic year"):
        calculate_mid_year_fee(
            "STU-POST10",
            card,
            admission_date="2027-01-16",
            academic_year=2026,
            calendar=ProrationCalendar.BILLING_10,
        )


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
