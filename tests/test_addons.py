"""Unit and acceptance tests for src/addons.py (BR-04, BR-05, V04-V06, E02)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from src.addons import (
    AddOnAllocationPolicy,
    AddOnEvent,
    AddOnEventType,
    DuplicateBookingError,
    OverlappingBookingError,
    RemovalProrationPolicy,
    RetroactiveChangeError,
    UnknownZoneError,
    allocate_addons_with_audit,
    attach_addons_to_schedule,
    book_hostel,
    book_transport,
    calculate_addon_schedule_charges,
    load_transport_rates_csv,
    process_hostel_events,
    process_hostel_withdrawal,
    process_transport_events,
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


def test_v04_e02_br04_transport_joining_day_15_vs_day_16() -> None:
    """V04 / E02 / BR-04: Joining on/before 15th bills full month; after 15th bills half."""
    rates = load_transport_rates_csv(TRANSPORT_CSV)

    b_15 = book_transport("STU-15", "B", date(2026, 6, 15), rate_card=rates)
    b_16 = book_transport("STU-16", "B", date(2026, 6, 16), rate_card=rates)

    amt_15_jun, half_15_jun = b_15.charge_for_month(2026, 6)
    amt_16_jun, half_16_jun = b_16.charge_for_month(2026, 6)

    assert amt_15_jun == Decimal("2400.00")
    assert half_15_jun is False
    assert amt_16_jun == Decimal("1200.00")
    assert half_16_jun is True

    assert b_16.charge_for_month(2026, 5) == (Decimal("0.00"), False)
    assert b_16.charge_for_month(2026, 7) == (Decimal("2400.00"), False)


def test_br04_transport_route_change_and_removal_events() -> None:
    """Week 3 Task 2: effective-dated route change and removal prorating."""
    rates = load_transport_rates_csv(TRANSPORT_CSV)
    events = [
        AddOnEvent(
            event_id="EVT-T1",
            student_id="STU-TRN",
            addon_type="TRANSPORT",
            event_type=AddOnEventType.ACTIVATE,
            effective_date=date(2026, 4, 10),
            zone="A",
        ),
        AddOnEvent(
            event_id="EVT-T2",
            student_id="STU-TRN",
            addon_type="TRANSPORT",
            event_type=AddOnEventType.CHANGE_ROUTE,
            effective_date=date(2026, 7, 10),  # <= 15th: July shifts cleanly to Zone C
            zone="C",
        ),
        AddOnEvent(
            event_id="EVT-T3",
            student_id="STU-TRN",
            addon_type="TRANSPORT",
            event_type=AddOnEventType.REMOVE,
            effective_date=date(2026, 10, 12),  # <= 15th: Oct half-month under default policy
        ),
    ]
    bookings = process_transport_events(events, rate_card=rates)
    assert len(bookings) == 2
    charges = calculate_addon_schedule_charges(
        academic_year=2026, transport_bookings=bookings
    )
    by_month = {(c.billing_year, c.billing_month): c.amount for c in charges}
    # Apr, May, Jun: Zone A (1800)
    assert by_month[(2026, 4)] == Decimal("1800.00")
    assert by_month[(2026, 6)] == Decimal("1800.00")
    # Jul, Aug, Sep: Zone C (3000)
    assert by_month[(2026, 7)] == Decimal("3000.00")
    assert by_month[(2026, 9)] == Decimal("3000.00")
    # Oct: removed on Oct 12 -> half month (1500); Nov+ unbilled
    assert by_month[(2026, 10)] == Decimal("1500.00")
    assert (2026, 11) not in by_month


def test_br04_duplicate_overlapping_and_retroactive_transport_rejected() -> None:
    """Week 3 Task 2: duplicate, overlapping, and unauthorized retroactive events fail clearly."""
    existing = book_transport("STU-DUP", "A", "2026-04-05", end_date="2026-07-31")

    with pytest.raises(DuplicateBookingError, match="Duplicate booking"):
        book_transport("STU-DUP", "B", "2026-04-05", existing_bookings=[existing])

    with pytest.raises(OverlappingBookingError, match="Overlapping bookings"):
        book_transport("STU-DUP", "B", "2026-06-15", existing_bookings=[existing])

    # Duplicate active event
    with pytest.raises(DuplicateBookingError, match="already has an active transport"):
        process_transport_events(
            [
                AddOnEvent("E1", "STU-X", "TRANSPORT", AddOnEventType.ACTIVATE, date(2026, 4, 1), zone="A"),
                AddOnEvent("E2", "STU-X", "TRANSPORT", AddOnEventType.ACTIVATE, date(2026, 5, 1), zone="B"),
            ]
        )

    # Unauthorized retroactive event blocked by billed_through_date
    with pytest.raises(RetroactiveChangeError, match="without authorization"):
        process_transport_events(
            [
                AddOnEvent("E3", "STU-Y", "TRANSPORT", AddOnEventType.ACTIVATE, date(2026, 4, 10), zone="A"),
            ],
            billed_through_date="2026-04-30",
        )

    # Authorized retroactive event succeeds
    auth_bookings = process_transport_events(
        [
            AddOnEvent(
                "E4",
                "STU-Y",
                "TRANSPORT",
                AddOnEventType.ACTIVATE,
                date(2026, 4, 10),
                zone="A",
                authorized_retroactive=True,
            ),
        ],
        billed_through_date="2026-04-30",
    )
    assert len(auth_bookings) == 1


def test_v05_br05_hostel_shared_single_deposit_once_and_room_change() -> None:
    """V05 / BR-05: Shared 9,000, Single 12,000, one-time deposit, withdrawal damages."""
    shared = book_hostel("STU-H1", HostelRoomType.SHARED, "2026-04-01")
    single = book_hostel("STU-H2", "SINGLE", "2026-04-01")

    assert shared.monthly_rate == Decimal("9000.00")
    assert shared.security_deposit == Decimal("9000.00")
    assert shared.security_deposit_due_now == Decimal("9000.00")

    assert single.monthly_rate == Decimal("12000.00")
    assert single.security_deposit == Decimal("12000.00")
    assert single.security_deposit_due_now == Decimal("12000.00")

    # Room switch via hostel events collects deposit only once
    accounts, settlements = process_hostel_events(
        [
            AddOnEvent("H1", "STU-HC", "HOSTEL", AddOnEventType.ACTIVATE, date(2026, 4, 5), room_type="SHARED"),
            AddOnEvent("H2", "STU-HC", "HOSTEL", AddOnEventType.CHANGE_ROOM, date(2026, 8, 1), room_type="SINGLE"),
            AddOnEvent("H3", "STU-HC", "HOSTEL", AddOnEventType.REMOVE, date(2026, 12, 20), damages=Decimal("1500.00")),
        ],
        removal_policy=RemovalProrationPolicy.FULL_MONTH_ON_ACTIVE,
    )
    assert len(accounts) == 2
    assert accounts[0].security_deposit_due_now == Decimal("9000.00")
    assert accounts[1].security_deposit_due_now == Decimal("0.00")
    assert len(settlements) == 1
    assert settlements[0].deposit_held == Decimal("9000.00")
    assert settlements[0].damages_deducted == Decimal("1500.00")
    assert settlements[0].refundable_amount == Decimal("7500.00")

    closed, settlement = process_hostel_withdrawal(
        single, "2026-12-20", damages="1500.00"
    )
    assert closed.deposit_refunded == Decimal("10500.00")
    assert settlement.refundable_amount == Decimal("10500.00")
    assert settlement.excess_damages_due == Decimal("0.00")


def test_v06_br05_hostel_with_concession_remains_undiscounted() -> None:
    """V06 / BR-05: Student concessions do NOT apply to hostel charges or security deposit."""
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

    booking = book_transport("STU-ATT", "A", "2026-08-16")
    charges = calculate_addon_schedule_charges(
        academic_year=2026, transport_booking=booking
    )
    assert len(charges) == 6
    assert charges[0].amount == Decimal("900.00")
    assert all(c.amount == Decimal("1800.00") for c in charges[1:])

    period_sched = attach_addons_to_schedule(
        base_schedule, charges, policy=AddOnAllocationPolicy.PERIOD_MATCH
    )
    assert period_sched[4].add_ons_due == Decimal("900.00")
    assert period_sched[5].add_ons_due == Decimal("1800.00")

    next_due_sched, audit = allocate_addons_with_audit(
        base_schedule, charges, policy=AddOnAllocationPolicy.NEXT_DUE_OR_LAST
    )
    assert next_due_sched[4].add_ons_due == Decimal("0.00")
    assert next_due_sched[5].add_ons_due == Decimal("2700.00")
    assert audit[0]["allocated_due_date"] == "2026-09-10"
