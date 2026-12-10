"""Transport & hostel rate cards, date-effective proration, deposits, and schedule attachment."""

from __future__ import annotations

import csv
from dataclasses import dataclass, replace
from datetime import date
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


class AddOnAllocationPolicy(str, Enum):
    """Policy for attaching mid-month/add-on charges onto Installment rows.

    PERIOD_MATCH: Matches (billing_year, billing_month) against Installment.billing_months,
        falling back to the next due installment or final installment.
    NEXT_DUE_OR_LAST: Places charges with effective_date > due_date onto the next installment
        with due_date >= effective_date (or the final installment if all due dates have passed).
    """

    PERIOD_MATCH = "PERIOD_MATCH"
    NEXT_DUE_OR_LAST = "NEXT_DUE_OR_LAST"


@dataclass(frozen=True)
class TransportBooking:
    """Date-effective transport subscription for a student (BR-04)."""

    student_id: str
    zone: str
    monthly_rate: Decimal
    start_date: date
    end_date: Optional[date] = None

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
) -> tuple[Decimal, bool]:
    """Compute date-effective monthly add-on charge (BR-04).

    Joining on/before the 15th bills the full monthly rate; after the 15th bills half.
    Subsequent active months bill the full monthly rate.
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
    if target_ym < start_ym:
        return ZERO, False
    if end is not None and target_ym > (end.year, end.month):
        return ZERO, False

    if target_ym == start_ym:
        if start.day <= 15:
            return rate, False
        return round_currency(rate * Decimal("0.5")), True

    return rate, False


def book_transport(
    student_id: str,
    zone: str,
    start_date: DateInput,
    *,
    rate_card: Optional[Mapping[str, Decimal]] = None,
    end_date: Optional[DateInput] = None,
) -> TransportBooking:
    """Create a date-effective TransportBooking for a student (BR-04)."""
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
    return TransportBooking(
        student_id=sid,
        zone=norm_zone,
        monthly_rate=rate,
        start_date=start,
        end_date=end,
    )


def book_hostel(
    student_id: str,
    room_type: Union[HostelRoomType, str],
    start_date: DateInput,
    *,
    end_date: Optional[DateInput] = None,
    deposit_already_collected: bool = False,
    rates: Optional[Mapping[HostelRoomType, Decimal]] = None,
    concession: Optional[Union[ConcessionResult, Mapping[str, Any]]] = None,
) -> HostelAccount:
    """Create a HostelAccount with one-time refundable security deposit (BR-05, V05, V06).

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

    deposit_due_now = ZERO if deposit_already_collected else monthly_rate
    return HostelAccount(
        student_id=sid,
        room_type=tier,
        monthly_rate=monthly_rate,
        start_date=start,
        security_deposit=monthly_rate,
        deposit_collected=True,
        security_deposit_due_now=deposit_due_now,
        end_date=end,
    )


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


def calculate_addon_schedule_charges(
    *,
    academic_year: int = 2026,
    transport_booking: Optional[TransportBooking] = None,
    hostel_account: Optional[HostelAccount] = None,
    billing_months: Optional[Sequence[tuple[int, int]]] = None,
) -> list[AddOnCharge]:
    """Generate monthly AddOnCharge records across the school billing cycle (Apr-Jan default)."""
    months = (
        list(billing_months)
        if billing_months is not None
        else billing_months_for_year(academic_year)
    )
    charges: list[AddOnCharge] = []

    for yr, mo in months:
        if transport_booking is not None:
            amount, is_half = transport_booking.charge_for_month(yr, mo)
            if amount > ZERO:
                eff = (
                    transport_booking.start_date
                    if (yr, mo) == (transport_booking.start_date.year, transport_booking.start_date.month)
                    else date(yr, mo, 1)
                )
                charges.append(
                    AddOnCharge(
                        student_id=transport_booking.student_id,
                        addon_type="TRANSPORT",
                        billing_year=yr,
                        billing_month=mo,
                        effective_date=eff,
                        amount=amount,
                        is_prorated_half_month=is_half,
                        description=(
                            f"Transport Zone {transport_booking.zone} "
                            f"({'half-month' if is_half else 'full-month'})"
                        ),
                    )
                )

        if hostel_account is not None:
            amount, is_half = hostel_account.charge_for_month(yr, mo)
            if amount > ZERO:
                eff = (
                    hostel_account.start_date
                    if (yr, mo) == (hostel_account.start_date.year, hostel_account.start_date.month)
                    else date(yr, mo, 1)
                )
                charges.append(
                    AddOnCharge(
                        student_id=hostel_account.student_id,
                        addon_type="HOSTEL",
                        billing_year=yr,
                        billing_month=mo,
                        effective_date=eff,
                        amount=amount,
                        is_prorated_half_month=is_half,
                        description=(
                            f"Hostel {hostel_account.room_type.value} "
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
