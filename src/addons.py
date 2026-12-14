"""Transport & hostel rate cards, dated events, proration, deposits, and schedule attachment."""

from __future__ import annotations

import csv
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence, Union

from src.installments import billing_months_for_year
from src.models import (
    AddOnCharge,
    ConcessionResult,
    DateInput,
    DecimalInput,
    HostelRoomType,
    Installment,
    ZERO,
    parse_iso_date,
    round_currency,
    to_decimal,
)

DEFAULT_TRANSPORT_RATES: dict[str, Decimal] = {
    "A": Decimal("1800.00"),
    "B": Decimal("2400.00"),
    "C": Decimal("3000.00"),
}

DEFAULT_HOSTEL_RATES: dict[HostelRoomType, Decimal] = {
    HostelRoomType.SHARED: Decimal("9000.00"),
    HostelRoomType.SINGLE: Decimal("12000.00"),
}


class UnknownZoneError(KeyError):
    """Raised when a transport route zone is not found in the rate card."""


class DuplicateBookingError(ValueError):
    """Raised when a duplicate transport/hostel booking or event ID is submitted."""


class OverlappingBookingError(ValueError):
    """Raised when two bookings of the same add-on type overlap in effective dates."""


class RetroactiveChangeError(ValueError):
    """Raised when an unauthorized retroactive add-on change is attempted."""


class AddOnAllocationPolicy(str, Enum):
    """Policy for attaching mid-month/add-on charges onto Installment rows."""

    PERIOD_MATCH = "PERIOD_MATCH"
    NEXT_DUE_OR_LAST = "NEXT_DUE_OR_LAST"


class RemovalProrationPolicy(str, Enum):
    """Policy for billing the month in which a transport or hostel service is removed.

    HALF_ON_OR_BEFORE_15: Removal on/before 15th bills half month (or 0 if removed on 1st);
        removal after 15th bills full month. Symmetric with BR-04 join rule.
    FULL_MONTH_ON_ACTIVE: Any active month (even partial) bills the full monthly rate.
    """

    HALF_ON_OR_BEFORE_15 = "HALF_ON_OR_BEFORE_15"
    FULL_MONTH_ON_ACTIVE = "FULL_MONTH_ON_ACTIVE"


class AddOnEventType(str, Enum):
    """Supported effective-dated add-on lifecycle events."""

    ACTIVATE = "ACTIVATE"
    CHANGE_ROUTE = "CHANGE_ROUTE"
    CHANGE_ROOM = "CHANGE_ROOM"
    REMOVE = "REMOVE"


@dataclass(frozen=True)
class AddOnEvent:
    """Effective-dated lifecycle event for transport or hostel (BR-04, BR-05)."""

    event_id: str
    student_id: str
    addon_type: str  # "TRANSPORT" or "HOSTEL"
    event_type: AddOnEventType
    effective_date: date
    zone: Optional[str] = None
    room_type: Optional[Union[HostelRoomType, str]] = None
    damages: Decimal = ZERO
    authorized_retroactive: bool = False

    def __post_init__(self) -> None:
        if not self.event_id.strip():
            raise ValueError("AddOnEvent.event_id cannot be empty.")
        if not self.student_id.strip():
            raise ValueError("AddOnEvent.student_id cannot be empty.")
        norm_addon = self.addon_type.strip().upper()
        if norm_addon not in {"TRANSPORT", "HOSTEL"}:
            raise ValueError(
                f"addon_type must be 'TRANSPORT' or 'HOSTEL', got {self.addon_type!r}"
            )
        object.__setattr__(self, "addon_type", norm_addon)
        object.__setattr__(
            self,
            "effective_date",
            parse_iso_date(self.effective_date, field_name="effective_date"),
        )
        if not isinstance(self.event_type, AddOnEventType):
            object.__setattr__(
                self,
                "event_type",
                AddOnEventType(str(self.event_type).strip().upper()),
            )
        damages_dec = round_currency(to_decimal(self.damages, field_name="damages"))
        if damages_dec < ZERO:
            raise ValueError(f"damages cannot be negative: {damages_dec}")
        object.__setattr__(self, "damages", damages_dec)


@dataclass(frozen=True)
class TransportBooking:
    """Date-effective transport subscription for a student (BR-04)."""

    student_id: str
    zone: str
    monthly_rate: Decimal
    start_date: date
    end_date: Optional[date] = None
    removal_policy: RemovalProrationPolicy = RemovalProrationPolicy.HALF_ON_OR_BEFORE_15

    def charge_for_month(
        self, billing_year: int, billing_month: int
    ) -> tuple[Decimal, bool]:
        """Return (amount, is_half_month_prorated) for the specified billing month."""
        return calculate_prorated_monthly_charge(
            monthly_rate=self.monthly_rate,
            start_date=self.start_date,
            billing_year=billing_year,
            billing_month=billing_month,
            end_date=self.end_date,
            removal_policy=self.removal_policy,
        )


@dataclass(frozen=True)
class HostelAccount:
    """Date-effective hostel booking and one-time security deposit tracker (BR-05).

    Security deposit is held separately from monthly/annual fee installments and
    receives zero concession discount.
    """

    student_id: str
    room_type: HostelRoomType
    monthly_rate: Decimal
    start_date: date
    security_deposit: Decimal
    deposit_collected: bool = True
    security_deposit_due_now: Decimal = ZERO
    end_date: Optional[date] = None
    withdrawal_date: Optional[date] = None
    damages_deducted: Decimal = ZERO
    deposit_refunded: Optional[Decimal] = None
    removal_policy: RemovalProrationPolicy = RemovalProrationPolicy.HALF_ON_OR_BEFORE_15

    def charge_for_month(
        self, billing_year: int, billing_month: int
    ) -> tuple[Decimal, bool]:
        """Return (amount, is_half_month_prorated) for the specified billing month."""
        return calculate_prorated_monthly_charge(
            monthly_rate=self.monthly_rate,
            start_date=self.start_date,
            billing_year=billing_year,
            billing_month=billing_month,
            end_date=self.end_date,
            removal_policy=self.removal_policy,
        )


@dataclass(frozen=True)
class HostelWithdrawalSettlement:
    """Settlement summary when a hostel resident withdraws (BR-05)."""

    student_id: str
    withdrawal_date: date
    deposit_held: Decimal
    damages_deducted: Decimal
    refundable_amount: Decimal
    excess_damages_due: Decimal


def load_transport_rates_csv(csv_path: Union[str, Path]) -> dict[str, Decimal]:
    """Load route-zone monthly transport rates from an official CSV file."""
    path = Path(csv_path)
    if not path.is_file():
        raise FileNotFoundError(f"Transport rate CSV file not found: {path}")

    rates: dict[str, Decimal] = {}
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"Transport rate CSV is empty: {path}")
        headers = {col.strip().lower() for col in reader.fieldnames if col}
        required = {"zone", "monthly_rate"}
        missing = required - headers
        if missing:
            raise ValueError(
                f"Transport rate CSV {path} missing required columns: {sorted(missing)}"
            )

        for row_num, raw_row in enumerate(reader, start=2):
            row = {
                k.strip().lower(): (v.strip() if v is not None else "")
                for k, v in raw_row.items()
                if k is not None
            }
            zone = row.get("zone", "").upper()
            if not zone:
                raise ValueError(f"Blank zone in transport CSV {path} at row {row_num}.")
            if zone in rates:
                raise ValueError(
                    f"Duplicate zone {zone!r} in transport CSV {path} at row {row_num}."
                )
            rate = round_currency(
                to_decimal(row["monthly_rate"], field_name="monthly_rate")
            )
            if rate < ZERO:
                raise ValueError(
                    f"Transport rate cannot be negative for zone {zone!r}: {rate}"
                )
            rates[zone] = rate

    if not rates:
        raise ValueError(f"Transport rate CSV contains no data rows: {path}")
    return rates


def get_transport_rate(
    zone: str,
    rate_card: Optional[Mapping[str, Decimal]] = None,
) -> tuple[str, Decimal]:
    """Lookup transport monthly rate by zone; fail clearly for unknown zones."""
    card = DEFAULT_TRANSPORT_RATES if rate_card is None else rate_card
    normalized = str(zone).strip().upper()
    if normalized not in card:
        available = ", ".join(sorted(card.keys()))
        raise UnknownZoneError(
            f"Unknown transport zone {zone!r}. Available zones: [{available}]"
        )
    return normalized, round_currency(to_decimal(card[normalized], field_name="rate"))


def calculate_prorated_monthly_charge(
    monthly_rate: DecimalInput,
    start_date: DateInput,
    billing_year: int,
    billing_month: int,
    *,
    end_date: Optional[DateInput] = None,
    removal_policy: RemovalProrationPolicy = RemovalProrationPolicy.HALF_ON_OR_BEFORE_15,
) -> tuple[Decimal, bool]:
    """Compute date-effective monthly add-on charge (BR-04, BR-05).

    - Joining on/before the 15th bills the full monthly rate; after the 15th bills half.
    - Removal in a later month follows `removal_policy` (default: <= 15th bills half,
      > 15th bills full; removal on the 1st of a month only bills half if active that day,
      unless end_date is the last day of the prior month).
    """
    if not (1 <= billing_month <= 12):
        raise ValueError(f"billing_month must be in 1..12, got {billing_month}")

    rate = round_currency(to_decimal(monthly_rate, field_name="monthly_rate"))
    if rate < ZERO:
        raise ValueError(f"monthly_rate cannot be negative: {rate}")

    start = parse_iso_date(start_date, field_name="start_date")
    end = parse_iso_date(end_date, field_name="end_date") if end_date is not None else None
    if end is not None and end < start:
        raise ValueError(
            f"end_date {end.isoformat()} cannot be before start_date {start.isoformat()}."
        )

    target_ym = (billing_year, billing_month)
    start_ym = (start.year, start.month)
    end_ym = (end.year, end.month) if end is not None else None

    if target_ym < start_ym:
        return ZERO, False
    if end_ym is not None and target_ym > end_ym:
        return ZERO, False

    is_start_month = target_ym == start_ym
    is_end_month = end_ym is not None and target_ym == end_ym

    if is_start_month and is_end_month:
        assert end is not None
        if start.day > 15:
            return round_currency(rate * Decimal("0.5")), True
        if removal_policy == RemovalProrationPolicy.HALF_ON_OR_BEFORE_15 and end.day <= 15:
            return round_currency(rate * Decimal("0.5")), True
        return rate, False

    if is_start_month:
        if start.day <= 15:
            return rate, False
        return round_currency(rate * Decimal("0.5")), True

    if is_end_month:
        assert end is not None
        if (
            removal_policy == RemovalProrationPolicy.HALF_ON_OR_BEFORE_15
            and end.day <= 15
        ):
            return round_currency(rate * Decimal("0.5")), True
        return rate, False

    return rate, False


def _ranges_overlap(
    start_a: date,
    end_a: Optional[date],
    start_b: date,
    end_b: Optional[date],
) -> bool:
    eff_end_a = end_a if end_a is not None else date.max
    eff_end_b = end_b if end_b is not None else date.max
    return start_a <= eff_end_b and start_b <= eff_end_a


def validate_no_overlapping_bookings(
    bookings: Sequence[Union[TransportBooking, HostelAccount]],
) -> None:
    """Ensure same-student bookings of the same type do not duplicate or overlap."""
    by_student: dict[str, list[Union[TransportBooking, HostelAccount]]] = {}
    for b in bookings:
        by_student.setdefault(b.student_id, []).append(b)

    for student_id, group in by_student.items():
        ordered = sorted(group, key=lambda x: x.start_date)
        for idx in range(len(ordered) - 1):
            curr = ordered[idx]
            nxt = ordered[idx + 1]
            if _ranges_overlap(curr.start_date, curr.end_date, nxt.start_date, nxt.end_date):
                if curr.start_date == nxt.start_date:
                    raise DuplicateBookingError(
                        f"Duplicate booking for student {student_id} starting on "
                        f"{curr.start_date.isoformat()}."
                    )
                raise OverlappingBookingError(
                    f"Overlapping bookings for student {student_id}: "
                    f"[{curr.start_date.isoformat()}..{curr.end_date.isoformat() if curr.end_date else 'OPEN'}] "
                    f"overlaps [{nxt.start_date.isoformat()}..{nxt.end_date.isoformat() if nxt.end_date else 'OPEN'}]."
                )


def book_transport(
    student_id: str,
    zone: str,
    start_date: DateInput,
    *,
    rate_card: Optional[Mapping[str, Decimal]] = None,
    end_date: Optional[DateInput] = None,
    existing_bookings: Sequence[TransportBooking] = (),
    removal_policy: RemovalProrationPolicy = RemovalProrationPolicy.HALF_ON_OR_BEFORE_15,
) -> TransportBooking:
    """Create a date-effective TransportBooking, checking duplicate/overlap conflicts (BR-04)."""
    sid = str(student_id).strip()
    if not sid:
        raise ValueError("student_id cannot be empty.")
    norm_zone, rate = get_transport_rate(zone, rate_card=rate_card)
    start = parse_iso_date(start_date, field_name="start_date")
    end = parse_iso_date(end_date, field_name="end_date") if end_date is not None else None
    if end is not None and end < start:
        raise ValueError(
            f"Transport end_date {end.isoformat()} cannot precede start_date {start.isoformat()}."
        )
    booking = TransportBooking(
        student_id=sid,
        zone=norm_zone,
        monthly_rate=rate,
        start_date=start,
        end_date=end,
        removal_policy=removal_policy,
    )
    if existing_bookings:
        validate_no_overlapping_bookings([*existing_bookings, booking])
    return booking


def book_hostel(
    student_id: str,
    room_type: Union[HostelRoomType, str],
    start_date: DateInput,
    *,
    end_date: Optional[DateInput] = None,
    deposit_already_collected: bool = False,
    held_deposit: Optional[DecimalInput] = None,
    rates: Optional[Mapping[HostelRoomType, Decimal]] = None,
    concession: Optional[Union[ConcessionResult, Mapping[str, Any]]] = None,
    existing_accounts: Sequence[HostelAccount] = (),
    removal_policy: RemovalProrationPolicy = RemovalProrationPolicy.HALF_ON_OR_BEFORE_15,
) -> HostelAccount:
    """Create a HostelAccount with one-time refundable security deposit (BR-05, E02/V05/V06).

    `concession` is accepted only for integration parity and intentionally ignored:
    under BR-05, hostel monthly charges and deposits receive NO concession discount.
    """
    _ = concession  # BR-05: explicitly ignored; no concessions on hostel fees
    sid = str(student_id).strip()
    if not sid:
        raise ValueError("student_id cannot be empty.")
    tier = HostelRoomType.coerce(room_type)
    rate_table = DEFAULT_HOSTEL_RATES if rates is None else rates
    if tier not in rate_table:
        raise ValueError(f"Hostel rate missing for room type {tier.value}.")

    monthly_rate = round_currency(
        to_decimal(rate_table[tier], field_name="hostel_monthly_rate")
    )
    start = parse_iso_date(start_date, field_name="start_date")
    end = parse_iso_date(end_date, field_name="end_date") if end_date is not None else None
    if end is not None and end < start:
        raise ValueError(
            f"Hostel end_date {end.isoformat()} cannot precede start_date {start.isoformat()}."
        )

    prior_accounts = [
        acc for acc in existing_accounts if acc.student_id == sid and acc.deposit_collected
    ]
    prior_deposit_collected = deposit_already_collected or bool(prior_accounts)
    if prior_deposit_collected:
        if held_deposit is not None:
            resolved_deposit = round_currency(
                to_decimal(held_deposit, field_name="held_deposit")
            )
        elif prior_accounts:
            resolved_deposit = prior_accounts[-1].security_deposit
        else:
            resolved_deposit = monthly_rate
        deposit_due_now = ZERO
    else:
        resolved_deposit = monthly_rate
        deposit_due_now = monthly_rate

    account = HostelAccount(
        student_id=sid,
        room_type=tier,
        monthly_rate=monthly_rate,
        start_date=start,
        security_deposit=resolved_deposit,
        deposit_collected=True,
        security_deposit_due_now=deposit_due_now,
        end_date=end,
        removal_policy=removal_policy,
    )
    if existing_accounts:
        validate_no_overlapping_bookings([*existing_accounts, account])
    return account


def process_hostel_withdrawal(
    account: HostelAccount,
    withdrawal_date: DateInput,
    *,
    damages: DecimalInput = ZERO,
) -> tuple[HostelAccount, HostelWithdrawalSettlement]:
    """Settle hostel withdrawal and calculate refundable security deposit less damages (BR-05)."""
    wd = parse_iso_date(withdrawal_date, field_name="withdrawal_date")
    if wd < account.start_date:
        raise ValueError(
            f"withdrawal_date {wd.isoformat()} cannot precede hostel start_date "
            f"{account.start_date.isoformat()}."
        )
    damages_dec = round_currency(to_decimal(damages, field_name="damages"))
    if damages_dec < ZERO:
        raise ValueError(f"damages cannot be negative: {damages_dec}")

    deposit_held = account.security_deposit if account.deposit_collected else ZERO
    if damages_dec <= deposit_held:
        refundable = round_currency(deposit_held - damages_dec)
        excess = ZERO
    else:
        refundable = ZERO
        excess = round_currency(damages_dec - deposit_held)

    updated = replace(
        account,
        end_date=wd,
        withdrawal_date=wd,
        damages_deducted=damages_dec,
        deposit_refunded=refundable,
    )
    settlement = HostelWithdrawalSettlement(
        student_id=account.student_id,
        withdrawal_date=wd,
        deposit_held=deposit_held,
        damages_deducted=damages_dec,
        refundable_amount=refundable,
        excess_damages_due=excess,
    )
    return updated, settlement


def _previous_month_end(d: date) -> date:
    first_of_month = date(d.year, d.month, 1)
    return first_of_month - timedelta(days=1)


def _next_month_start(d: date) -> date:
    if d.month == 12:
        return date(d.year + 1, 1, 1)
    return date(d.year, d.month + 1, 1)


def process_transport_events(
    events: Sequence[AddOnEvent],
    *,
    rate_card: Optional[Mapping[str, Decimal]] = None,
    billed_through_date: Optional[DateInput] = None,
    removal_policy: RemovalProrationPolicy = RemovalProrationPolicy.HALF_ON_OR_BEFORE_15,
) -> list[TransportBooking]:
    """Process effective-dated transport activation, route change, and removal events (BR-04).

    Enforces duplicate event/booking checks, overlap prevention, and retroactive guardrails.
    """
    billed_cutoff = (
        parse_iso_date(billed_through_date, field_name="billed_through_date")
        if billed_through_date is not None
        else None
    )
    seen_event_ids: set[str] = set()
    bookings_by_student: dict[str, list[TransportBooking]] = {}
    active_by_student: dict[str, Optional[TransportBooking]] = {}
    last_event_date_by_student: dict[str, date] = {}

    for ev in events:
        if ev.addon_type != "TRANSPORT":
            raise ValueError(f"Expected TRANSPORT event, got {ev.addon_type!r}.")
        if ev.event_id in seen_event_ids:
            raise DuplicateBookingError(f"Duplicate add-on event_id: {ev.event_id!r}")
        seen_event_ids.add(ev.event_id)

        if (
            billed_cutoff is not None
            and ev.effective_date <= billed_cutoff
            and not ev.authorized_retroactive
        ):
            raise RetroactiveChangeError(
                f"Retroactive transport event {ev.event_id!r} effective {ev.effective_date.isoformat()} "
                f"precedes or equals billed_through_date {billed_cutoff.isoformat()} without authorization."
            )

        prev_ev_date = last_event_date_by_student.get(ev.student_id)
        if (
            prev_ev_date is not None
            and ev.effective_date < prev_ev_date
            and not ev.authorized_retroactive
        ):
            raise RetroactiveChangeError(
                f"Out-of-order retroactive transport event {ev.event_id!r} ({ev.effective_date.isoformat()}) "
                f"precedes prior event ({prev_ev_date.isoformat()})."
            )
        last_event_date_by_student[ev.student_id] = ev.effective_date

        existing = bookings_by_student.setdefault(ev.student_id, [])
        active = active_by_student.get(ev.student_id)

        if ev.event_type == AddOnEventType.ACTIVATE:
            if ev.zone is None:
                raise ValueError(f"Transport ACTIVATE event {ev.event_id!r} requires zone.")
            if active is not None and active.end_date is None:
                raise DuplicateBookingError(
                    f"Student {ev.student_id} already has an active transport booking "
                    f"(zone {active.zone} since {active.start_date.isoformat()})."
                )
            new_booking = book_transport(
                ev.student_id,
                ev.zone,
                ev.effective_date,
                rate_card=rate_card,
                existing_bookings=existing,
                removal_policy=removal_policy,
            )
            existing.append(new_booking)
            active_by_student[ev.student_id] = new_booking

        elif ev.event_type == AddOnEventType.CHANGE_ROUTE:
            if ev.zone is None:
                raise ValueError(f"Transport CHANGE_ROUTE event {ev.event_id!r} requires zone.")
            if active is None or active.end_date is not None:
                raise ValueError(
                    f"Cannot change route for student {ev.student_id}: no active transport booking."
                )
            norm_zone, _ = get_transport_rate(ev.zone, rate_card=rate_card)
            if norm_zone == active.zone:
                raise DuplicateBookingError(
                    f"Student {ev.student_id} is already on transport zone {norm_zone}."
                )
            if ev.effective_date < active.start_date:
                raise RetroactiveChangeError(
                    f"Route change {ev.effective_date.isoformat()} cannot precede booking start "
                    f"{active.start_date.isoformat()}."
                )
            if ev.effective_date.day <= 15:
                if (ev.effective_date.year, ev.effective_date.month) == (
                    active.start_date.year,
                    active.start_date.month,
                ):
                    existing.pop()
                    new_start = ev.effective_date
                else:
                    closed = replace(active, end_date=_previous_month_end(ev.effective_date))
                    existing[-1] = closed
                    new_start = date(ev.effective_date.year, ev.effective_date.month, 1)
            else:
                month_end = _previous_month_end(_next_month_start(ev.effective_date))
                closed = replace(active, end_date=month_end)
                existing[-1] = closed
                new_start = _next_month_start(ev.effective_date)

            new_booking = book_transport(
                ev.student_id,
                norm_zone,
                new_start,
                rate_card=rate_card,
                existing_bookings=existing,
                removal_policy=removal_policy,
            )
            existing.append(new_booking)
            active_by_student[ev.student_id] = new_booking

        elif ev.event_type == AddOnEventType.REMOVE:
            if active is None or active.end_date is not None:
                raise ValueError(
                    f"Cannot remove transport for student {ev.student_id}: no active booking."
                )
            if ev.effective_date < active.start_date:
                raise RetroactiveChangeError(
                    f"Removal date {ev.effective_date.isoformat()} precedes start date "
                    f"{active.start_date.isoformat()}."
                )
            closed = replace(active, end_date=ev.effective_date)
            existing[-1] = closed
            active_by_student[ev.student_id] = None

        else:
            raise ValueError(
                f"Unsupported event_type {ev.event_type.value} for TRANSPORT event {ev.event_id!r}."
            )

    all_bookings: list[TransportBooking] = []
    for student_bookings in bookings_by_student.values():
        validate_no_overlapping_bookings(student_bookings)
        all_bookings.extend(student_bookings)
    return all_bookings


def process_hostel_events(
    events: Sequence[AddOnEvent],
    *,
    rates: Optional[Mapping[HostelRoomType, Decimal]] = None,
    billed_through_date: Optional[DateInput] = None,
    removal_policy: RemovalProrationPolicy = RemovalProrationPolicy.HALF_ON_OR_BEFORE_15,
) -> tuple[list[HostelAccount], list[HostelWithdrawalSettlement]]:
    """Process effective-dated hostel activation, room change, and removal events (BR-05)."""
    billed_cutoff = (
        parse_iso_date(billed_through_date, field_name="billed_through_date")
        if billed_through_date is not None
        else None
    )
    seen_event_ids: set[str] = set()
    accounts_by_student: dict[str, list[HostelAccount]] = {}
    active_by_student: dict[str, Optional[HostelAccount]] = {}
    last_event_date_by_student: dict[str, date] = {}
    settlements: list[HostelWithdrawalSettlement] = []

    for ev in events:
        if ev.addon_type != "HOSTEL":
            raise ValueError(f"Expected HOSTEL event, got {ev.addon_type!r}.")
        if ev.event_id in seen_event_ids:
            raise DuplicateBookingError(f"Duplicate add-on event_id: {ev.event_id!r}")
        seen_event_ids.add(ev.event_id)

        if (
            billed_cutoff is not None
            and ev.effective_date <= billed_cutoff
            and not ev.authorized_retroactive
        ):
            raise RetroactiveChangeError(
                f"Retroactive hostel event {ev.event_id!r} effective {ev.effective_date.isoformat()} "
                f"precedes or equals billed_through_date {billed_cutoff.isoformat()} without authorization."
            )

        prev_ev_date = last_event_date_by_student.get(ev.student_id)
        if (
            prev_ev_date is not None
            and ev.effective_date < prev_ev_date
            and not ev.authorized_retroactive
        ):
            raise RetroactiveChangeError(
                f"Out-of-order retroactive hostel event {ev.event_id!r} ({ev.effective_date.isoformat()}) "
                f"precedes prior event ({prev_ev_date.isoformat()})."
            )
        last_event_date_by_student[ev.student_id] = ev.effective_date

        existing = accounts_by_student.setdefault(ev.student_id, [])
        active = active_by_student.get(ev.student_id)

        if ev.event_type == AddOnEventType.ACTIVATE:
            if ev.room_type is None:
                raise ValueError(f"Hostel ACTIVATE event {ev.event_id!r} requires room_type.")
            if active is not None and active.end_date is None:
                raise DuplicateBookingError(
                    f"Student {ev.student_id} already has an active hostel booking "
                    f"({active.room_type.value} since {active.start_date.isoformat()})."
                )
            new_acc = book_hostel(
                ev.student_id,
                ev.room_type,
                ev.effective_date,
                rates=rates,
                existing_accounts=existing,
                removal_policy=removal_policy,
            )
            existing.append(new_acc)
            active_by_student[ev.student_id] = new_acc

        elif ev.event_type == AddOnEventType.CHANGE_ROOM:
            if ev.room_type is None:
                raise ValueError(f"Hostel CHANGE_ROOM event {ev.event_id!r} requires room_type.")
            if active is None or active.end_date is not None:
                raise ValueError(
                    f"Cannot change hostel room for student {ev.student_id}: no active booking."
                )
            tier = HostelRoomType.coerce(ev.room_type)
            if tier == active.room_type:
                raise DuplicateBookingError(
                    f"Student {ev.student_id} is already in {tier.value} hostel room."
                )
            if ev.effective_date < active.start_date:
                raise RetroactiveChangeError(
                    f"Room change {ev.effective_date.isoformat()} cannot precede booking start "
                    f"{active.start_date.isoformat()}."
                )
            if ev.effective_date.day <= 15:
                if (ev.effective_date.year, ev.effective_date.month) == (
                    active.start_date.year,
                    active.start_date.month,
                ):
                    existing.pop()
                    new_start = ev.effective_date
                else:
                    closed = replace(active, end_date=_previous_month_end(ev.effective_date))
                    existing[-1] = closed
                    new_start = date(ev.effective_date.year, ev.effective_date.month, 1)
            else:
                month_end = _previous_month_end(_next_month_start(ev.effective_date))
                closed = replace(active, end_date=month_end)
                existing[-1] = closed
                new_start = _next_month_start(ev.effective_date)

            new_acc = book_hostel(
                ev.student_id,
                tier,
                new_start,
                deposit_already_collected=True,
                held_deposit=active.security_deposit,
                rates=rates,
                existing_accounts=existing,
                removal_policy=removal_policy,
            )
            existing.append(new_acc)
            active_by_student[ev.student_id] = new_acc

        elif ev.event_type == AddOnEventType.REMOVE:
            if active is None or active.end_date is not None:
                raise ValueError(
                    f"Cannot remove hostel for student {ev.student_id}: no active booking."
                )
            updated_acc, settlement = process_hostel_withdrawal(
                active,
                ev.effective_date,
                damages=ev.damages,
            )
            existing[-1] = updated_acc
            active_by_student[ev.student_id] = None
            settlements.append(settlement)

        else:
            raise ValueError(
                f"Unsupported event_type {ev.event_type.value} for HOSTEL event {ev.event_id!r}."
            )

    all_accounts: list[HostelAccount] = []
    for student_accounts in accounts_by_student.values():
        validate_no_overlapping_bookings(student_accounts)
        all_accounts.extend(student_accounts)
    return all_accounts, settlements


def calculate_addon_schedule_charges(
    *,
    academic_year: int = 2026,
    transport_booking: Optional[TransportBooking] = None,
    hostel_account: Optional[HostelAccount] = None,
    transport_bookings: Sequence[TransportBooking] = (),
    hostel_accounts: Sequence[HostelAccount] = (),
    billing_months: Optional[Sequence[tuple[int, int]]] = None,
) -> list[AddOnCharge]:
    """Generate monthly AddOnCharge records across the school billing cycle (Apr-Jan default)."""
    months = (
        list(billing_months)
        if billing_months is not None
        else billing_months_for_year(academic_year)
    )
    t_list = list(transport_bookings)
    if transport_booking is not None:
        t_list.append(transport_booking)
    if t_list:
        validate_no_overlapping_bookings(t_list)

    h_list = list(hostel_accounts)
    if hostel_account is not None:
        h_list.append(hostel_account)
    if h_list:
        validate_no_overlapping_bookings(h_list)

    charges: list[AddOnCharge] = []
    for yr, mo in months:
        for tb in t_list:
            amount, is_half = tb.charge_for_month(yr, mo)
            if amount > ZERO:
                eff = (
                    tb.start_date
                    if (yr, mo) == (tb.start_date.year, tb.start_date.month)
                    else date(yr, mo, 1)
                )
                charges.append(
                    AddOnCharge(
                        student_id=tb.student_id,
                        addon_type="TRANSPORT",
                        billing_year=yr,
                        billing_month=mo,
                        effective_date=eff,
                        amount=amount,
                        is_prorated_half_month=is_half,
                        description=(
                            f"Transport Zone {tb.zone} "
                            f"({'half-month' if is_half else 'full-month'})"
                        ),
                    )
                )

        for ha in h_list:
            amount, is_half = ha.charge_for_month(yr, mo)
            if amount > ZERO:
                eff = (
                    ha.start_date
                    if (yr, mo) == (ha.start_date.year, ha.start_date.month)
                    else date(yr, mo, 1)
                )
                charges.append(
                    AddOnCharge(
                        student_id=ha.student_id,
                        addon_type="HOSTEL",
                        billing_year=yr,
                        billing_month=mo,
                        effective_date=eff,
                        amount=amount,
                        is_prorated_half_month=is_half,
                        description=(
                            f"Hostel {ha.room_type.value} "
                            f"({'half-month' if is_half else 'full-month'}, undiscounted)"
                        ),
                    )
                )

    return charges


def allocate_addons_with_audit(
    schedule: Sequence[Installment],
    addon_charges: Sequence[AddOnCharge],
    *,
    policy: AddOnAllocationPolicy = AddOnAllocationPolicy.PERIOD_MATCH,
) -> tuple[list[Installment], list[dict[str, Any]]]:
    """Attach AddOnCharge items onto Installments and return an allocation audit trail."""
    if not schedule:
        if addon_charges:
            raise ValueError("Cannot attach add-on charges to an empty schedule.")
        return [], []

    sorted_indices = sorted(range(len(schedule)), key=lambda i: schedule[i].due_date)
    added_amounts: dict[int, Decimal] = {i: ZERO for i in range(len(schedule))}
    audit_log: list[dict[str, Any]] = []

    for charge in addon_charges:
        if charge.student_id != schedule[0].student_id:
            raise ValueError(
                f"AddOnCharge student_id {charge.student_id!r} does not match "
                f"schedule student_id {schedule[0].student_id!r}."
            )
        target_idx: Optional[int] = None
        period = (charge.billing_year, charge.billing_month)

        if policy == AddOnAllocationPolicy.PERIOD_MATCH:
            for idx in sorted_indices:
                if period in schedule[idx].billing_months:
                    target_idx = idx
                    break
            if target_idx is None:
                for idx in sorted_indices:
                    if schedule[idx].due_date >= charge.effective_date:
                        target_idx = idx
                        break
            if target_idx is None:
                target_idx = sorted_indices[-1]
        elif policy == AddOnAllocationPolicy.NEXT_DUE_OR_LAST:
            for idx in sorted_indices:
                if schedule[idx].due_date >= charge.effective_date:
                    target_idx = idx
                    break
            if target_idx is None:
                target_idx = sorted_indices[-1]
        else:
            raise ValueError(f"Unsupported AddOnAllocationPolicy: {policy}")

        added_amounts[target_idx] = round_currency(
            added_amounts[target_idx] + charge.amount
        )
        audit_log.append(
            {
                "addon_type": charge.addon_type,
                "billing_period": f"{charge.billing_year:04d}-{charge.billing_month:02d}",
                "effective_date": charge.effective_date.isoformat(),
                "amount": str(charge.amount),
                "allocated_installment_id": schedule[target_idx].installment_id,
                "allocated_due_date": schedule[target_idx].due_date.isoformat(),
                "policy": policy.value,
            }
        )

    updated = [
        replace(inst, add_ons_due=round_currency(inst.add_ons_due + added_amounts[idx]))
        for idx, inst in enumerate(schedule)
    ]
    return updated, audit_log


def attach_addons_to_schedule(
    schedule: Sequence[Installment],
    addon_charges: Sequence[AddOnCharge],
    *,
    policy: AddOnAllocationPolicy = AddOnAllocationPolicy.PERIOD_MATCH,
) -> list[Installment]:
    """Return a new Installment list with add-on charges attached to `add_ons_due`."""
    updated, _audit = allocate_addons_with_audit(schedule, addon_charges, policy=policy)
    return updated
