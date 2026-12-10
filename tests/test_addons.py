"""Unit and acceptance tests for src/addons.py (V04, V05, V06, BR-04, BR-05)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from src.addons import (
    AddOnAllocationPolicy,
    UnknownZoneError,
    allocate_addons_with_audit,
    attach_addons_to_schedule,
    book_hostel,
    book_transport,
    calculate_addon_schedule_charges,
    load_transport_rates_csv,
    process_hostel_withdrawal,
)
from src.fees import annual_fee_breakdown
from src.installments import generate_installment_schedule
from src.models import ConcessionResult, FeeStructure, HostelRoomType, PlanType

TRANSPORT_CSV = Path(__file__).resolve().parents[1] / "data" / "transport_rates.csv"


def test_load_transport_rates_csv_and_unknown_zone_error() -> None:
    rates = load_transport_rates_csv(TRANSPORT_CSV)
    assert rates == {
        "A": Decimal("1800.00"),
        "B": Decimal("2400.00"),
        "C": Decimal("3000.00"),
    }

    with pytest.raises(UnknownZoneError, match="Unknown transport zone 'Z'"):
        book_transport("STU-01", "Z", "2026-04-05", rate_card=rates)


def test_v04_transport_joining_day_15_vs_day_16() -> None:
    """V04: Joining on/before 15th bills full month; after 15th bills half month."""
    rates = load_transport_rates_csv(TRANSPORT_CSV)

    b_15 = book_transport("STU-15", "B", date(2026, 6, 15), rate_card=rates)
    b_16 = book_transport("STU-16", "B", date(2026, 6, 16), rate_card=rates)

    # Joining month (June 2026)
    amt_15_jun, half_15_jun = b_15.charge_for_month(2026, 6)
    amt_16_jun, half_16_jun = b_16.charge_for_month(2026, 6)

    assert amt_15_jun == Decimal("2400.00")
    assert half_15_jun is False

    assert amt_16_jun == Decimal("1200.00")
    assert half_16_jun is True

    # Subsequent month (July 2026) is full month for both, and May 2026 is 0
    assert b_16.charge_for_month(2026, 5) == (Decimal("0.00"), False)
    assert b_16.charge_for_month(2026, 7) == (Decimal("2400.00"), False)


def test_v05_hostel_shared_and_single_with_one_deposit_and_withdrawal() -> None:
    """V05: Hostel shared = 9,000/mo, single = 12,000/mo; one-time deposit less damages."""
    shared = book_hostel("STU-H1", HostelRoomType.SHARED, "2026-04-01")
    single = book_hostel("STU-H2", "SINGLE", "2026-04-01")

    assert shared.monthly_rate == Decimal("9000.00")
    assert shared.security_deposit == Decimal("9000.00")
    assert shared.security_deposit_due_now == Decimal("9000.00")

    assert single.monthly_rate == Decimal("12000.00")
    assert single.security_deposit == Decimal("12000.00")
    assert single.security_deposit_due_now == Decimal("12000.00")

    # Deposit collected once (re-booking/renewal does not collect a second deposit)
    renewal = book_hostel(
        "STU-H1",
        HostelRoomType.SHARED,
        "2026-08-01",
        deposit_already_collected=True,
    )
    assert renewal.security_deposit == Decimal("9000.00")
    assert renewal.security_deposit_due_now == Decimal("0.00")

    # Withdrawal returns security deposit less damages
    closed, settlement = process_hostel_withdrawal(
        single, "2026-12-20", damages="1500.00"
    )
    assert closed.deposit_refunded == Decimal("10500.00")
    assert settlement.refundable_amount == Decimal("10500.00")
    assert settlement.excess_damages_due == Decimal("0.00")


def test_v06_hostel_with_concession_remains_undiscounted() -> None:
    """V06: Student concessions do NOT apply to hostel charges or security deposit."""
    heavy_concession = ConcessionResult(
        student_id="STU-V06",
        category_rate=Decimal("0.50"),
        sibling_rate=Decimal("0.25"),
        combined_rate=Decimal("0.75"),
    )
    hostel = book_hostel(
        "STU-V06",
        HostelRoomType.SINGLE,
        "2026-04-10",
        concession=heavy_concession,
    )
    charges = calculate_addon_schedule_charges(
        academic_year=2026,
        hostel_account=hostel,
    )

    assert hostel.monthly_rate == Decimal("12000.00")
    assert hostel.security_deposit == Decimal("12000.00")
    assert len(charges) == 10
    assert all(c.amount == Decimal("12000.00") for c in charges)
    assert sum(c.amount for c in charges) == Decimal("120000.00")


def test_attach_addons_to_schedule_and_midmonth_audit() -> None:
    card = FeeStructure(
        grade="6",
        tuition="60000.00",
        development="10000.00",
        lab="4000.00",
        activity="3500.00",
        exam="2500.00",
    )
    calc = annual_fee_breakdown("STU-ATT", card, None, PlanType.MONTHLY)
    base_schedule = generate_installment_schedule(calc, academic_year=2026)

    # Student joins Zone A transport on Aug 16 (after Aug 10 due date, half month = 900.00)
    booking = book_transport("STU-ATT", "A", "2026-08-16")
    charges = calculate_addon_schedule_charges(
        academic_year=2026, transport_booking=booking
    )
    assert len(charges) == 6  # Aug..Jan
    assert charges[0].amount == Decimal("900.00")  # Aug half-month
    assert all(c.amount == Decimal("1800.00") for c in charges[1:])  # Sep..Jan full

    # Policy 1: PERIOD_MATCH places Aug charge on Aug installment (index 4)
    period_sched = attach_addons_to_schedule(
        base_schedule, charges, policy=AddOnAllocationPolicy.PERIOD_MATCH
    )
    assert period_sched[4].add_ons_due == Decimal("900.00")
    assert period_sched[5].add_ons_due == Decimal("1800.00")

    # Policy 2: NEXT_DUE_OR_LAST moves post-10th Aug 16 charge to Sep 10 installment
    next_due_sched, audit = allocate_addons_with_audit(
        base_schedule, charges, policy=AddOnAllocationPolicy.NEXT_DUE_OR_LAST
    )
    assert next_due_sched[4].add_ons_due == Decimal("0.00")
    assert next_due_sched[5].add_ons_due == Decimal("2700.00")  # 900 (Aug) + 1800 (Sep)
    assert audit[0]["allocated_due_date"] == "2026-09-10"
