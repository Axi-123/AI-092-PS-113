"""Installment schedule generation (ANNUAL, TERM, MONTHLY) and plan-change validation."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP
from typing import Any, Mapping, Optional, Sequence, Union

from src.fees import ProrationCalendar, calculate_annual_fee, calculate_mid_year_fee
from src.models import (
    CENT,
    CalculatedFee,
    ConcessionResult,
    DateInput,
    DecimalInput,
    FeeStructure,
    Installment,
    InstallmentStatus,
    PlanType,
    Student,
    ZERO,
    parse_iso_date,
    round_currency,
)

TERM_WEIGHTS: tuple[tuple[str, int, int, Decimal, tuple[int, ...]], ...] = (
    # (label, year_offset, month, weight, covered_months_in_term)
    ("Term 1 (Apr-Jul)", 0, 4, Decimal("0.40"), (4, 5, 6, 7)),
    ("Term 2 (Aug-Nov)", 0, 8, Decimal("0.30"), (8, 9, 10, 11)),
    ("Term 3 (Dec-Jan)", 0, 12, Decimal("0.30"), (12, 1)),
)


class PlanChangeError(ValueError):
    """Raised when a payment plan change violates BR-01 (e.g. after first due date)."""


def billing_months_for_year(academic_year: int) -> list[tuple[int, int]]:
    """Return the 10 standard monthly billing periods (Apr through Jan)."""
    return [(academic_year, m) for m in range(4, 13)] + [(academic_year + 1, 1)]


def _split_equal_with_last_residue(amount: Decimal, count: int) -> list[Decimal]:
    """Split `amount` into `count` shares where the first count-1 are equal and the last absorbs residue."""
    if count <= 0:
        raise ValueError(f"count must be positive, got {count}")
    if count == 1:
        return [round_currency(amount)]

    n = Decimal(count)
    base = (amount / n).quantize(CENT, rounding=ROUND_HALF_UP)
    if base * (count - 1) > amount:
        base = (amount / n).quantize(CENT, rounding=ROUND_DOWN)
    residue = round_currency(amount - base * (count - 1))
    return [base] * (count - 1) + [residue]


def _split_by_weights_with_last_residue(
    amount: Decimal,
    weights: Sequence[Decimal],
) -> list[Decimal]:
    """Split `amount` across proportional weights; final bucket absorbs exact rounding residue."""
    if not weights:
        raise ValueError("weights cannot be empty")
    if len(weights) == 1:
        return [round_currency(amount)]
    total_weight = sum(weights, ZERO)
    if total_weight <= ZERO:
        raise ValueError(f"Total weight must be positive, got {total_weight}")

    shares: list[Decimal] = []
    running = ZERO
    for weight in weights[:-1]:
        share = round_currency(amount * (weight / total_weight))
        shares.append(share)
        running += share
    shares.append(round_currency(amount - running))
    return shares


def generate_installment_schedule(
    calculated_fee: CalculatedFee,
    plan: Optional[Union[PlanType, str]] = None,
    *,
    academic_year: int = 2026,
    monthly_due_day: int = 10,
) -> list[Installment]:
    """Generate ANNUAL, TERM, or MONTHLY installments from a CalculatedFee (BR-01, BR-12)."""
    if not (1 <= monthly_due_day <= 28):
        raise ValueError(f"monthly_due_day must be between 1 and 28, got {monthly_due_day}")

    resolved_plan = (
        PlanType.coerce(plan)
        if plan is not None
        else calculated_fee.plan
    )
    if resolved_plan is None:
        raise ValueError("plan must be provided when calculated_fee.plan is None.")
    if calculated_fee.plan is not None and calculated_fee.plan != resolved_plan:
        raise ValueError(
            f"CalculatedFee was computed for plan {calculated_fee.plan.value}, "
            f"cannot generate schedule for {resolved_plan.value} without recalculating."
        )

    student_id = calculated_fee.student_id
    tuition_payable = calculated_fee.net_tuition_after_plan_discount
    other_payable = calculated_fee.non_tuition_total
    all_billing_months = billing_months_for_year(academic_year)

    start_month = calculated_fee.included_start_month
    if start_month is not None:
        active_billing_months = [m for m in all_billing_months if m >= start_month]
    else:
        active_billing_months = list(all_billing_months)

    if resolved_plan == PlanType.ANNUAL:
        if start_month is not None and start_month > (academic_year, 4):
            due = date(start_month[0], start_month[1], monthly_due_day)
        else:
            due = date(academic_year, 4, 10)
        covered = tuple(active_billing_months) if active_billing_months else (
            (start_month,) if start_month else ()
        )
        return [
            Installment(
                installment_id=f"{student_id}-{academic_year}-ANN-01",
                student_id=student_id,
                due_date=due,
                tuition_due=tuition_payable,
                other_heads_due=other_payable,
                label="Annual Full Payment",
                billing_months=covered,
            )
        ]

    if resolved_plan == PlanType.TERM:
        term_specs: list[tuple[str, date, Decimal, tuple[tuple[int, int], ...]]] = []
        for label, y_off, m_num, weight, covered_m in TERM_WEIGHTS:
            covered_tuples = tuple(
                (academic_year + (1 if cm == 1 else 0), cm) for cm in covered_m
            )
            if start_month is not None:
                covered_tuples = tuple(ct for ct in covered_tuples if ct >= start_month)
                if not covered_tuples:
                    continue
                first_y, first_m = covered_tuples[0]
                due = (
                    date(academic_year + y_off, m_num, 10)
                    if (academic_year + y_off, m_num) >= start_month
                    else date(first_y, first_m, monthly_due_day)
                )
            else:
                due = date(academic_year + y_off, m_num, 10)
            term_specs.append((label, due, weight, covered_tuples))

        if not term_specs:
            # Mid-year admission in Feb/Mar after the 10-month billing cycle
            assert start_month is not None
            term_specs.append(
                (
                    f"Mid-Year Term ({start_month[0]:04d}-{start_month[1]:02d})",
                    date(start_month[0], start_month[1], monthly_due_day),
                    Decimal("1.00"),
                    (start_month,),
                )
            )

        weights = [spec[2] for spec in term_specs]
        tuition_shares = _split_by_weights_with_last_residue(tuition_payable, weights)
        other_shares = _split_by_weights_with_last_residue(other_payable, weights)

        schedule: list[Installment] = []
        for idx, (label, due, _w, covered) in enumerate(term_specs, start=1):
            schedule.append(
                Installment(
                    installment_id=f"{student_id}-{academic_year}-TRM-{idx:02d}",
                    student_id=student_id,
                    due_date=due,
                    tuition_due=tuition_shares[idx - 1],
                    other_heads_due=other_shares[idx - 1],
                    label=label,
                    billing_months=covered,
                )
            )
        return schedule

    # PlanType.MONTHLY: 10 equal installments Apr-Jan, January absorbs rounding residue
    target_months = active_billing_months
    if not target_months and start_month is not None:
        target_months = [start_month]

    n_months = len(target_months)
    tuition_shares = _split_equal_with_last_residue(tuition_payable, n_months)
    other_shares = _split_equal_with_last_residue(other_payable, n_months)

    # BR-01 floors the combined whole-rupee demand. Keep the existing paise
    # split for fractional cards. January receives the remaining amount by head.
    if calculated_fee.annual_total == calculated_fee.annual_total.to_integral_value():
        base = calculated_fee.annual_total // n_months
        tuition_base = min(base, (tuition_payable / n_months).quantize(CENT, rounding=ROUND_DOWN))
        other_base = base - tuition_base
        if other_base * (n_months - 1) > other_payable:
            other_base = (other_payable / n_months).quantize(CENT, rounding=ROUND_DOWN)
            tuition_base = base - other_base
        tuition_shares = [tuition_base] * (n_months - 1) + [tuition_payable - tuition_base * (n_months - 1)]
        other_shares = [other_base] * (n_months - 1) + [other_payable - other_base * (n_months - 1)]
    schedule = []
    for idx, (yr, mo) in enumerate(target_months, start=1):
        due = date(yr, mo, monthly_due_day)
        schedule.append(
            Installment(
                installment_id=f"{student_id}-{academic_year}-MON-{idx:02d}",
                student_id=student_id,
                due_date=due,
                tuition_due=tuition_shares[idx - 1],
                other_heads_due=other_shares[idx - 1],
                label=f"Month {due.strftime('%b %Y')}",
                billing_months=((yr, mo),),
            )
        )
    return schedule


def change_payment_plan(
    student_or_id: Union[Student, str],
    fee_source: Union[FeeStructure, Mapping[str, FeeStructure]],
    concession: Optional[Union[ConcessionResult, Mapping[str, Any]]],
    current_schedule: Sequence[Installment],
    new_plan: Union[PlanType, str],
    as_of_date: DateInput,
    *,
    academic_year: int = 2026,
    grade: Optional[str] = None,
    include_admission_fee: bool = False,
    admission_fee: Optional[DecimalInput] = None,
    is_mid_year: bool = False,
    admission_date: Optional[DateInput] = None,
    calendar: ProrationCalendar = ProrationCalendar.BILLING_10,
    monthly_due_day: int = 10,
) -> tuple[CalculatedFee, list[Installment]]:
    """Switch a student's payment plan strictly before the first due date (BR-01, V08)."""
    if not current_schedule:
        raise PlanChangeError("Cannot change payment plan on an empty installment schedule.")

    as_of = parse_iso_date(as_of_date, field_name="as_of_date")
    first_due_date = min(inst.due_date for inst in current_schedule)
    if as_of >= first_due_date:
        raise PlanChangeError(
            f"Plan change rejected: as_of_date {as_of.isoformat()} is not before "
            f"the first due date {first_due_date.isoformat()}."
        )

    total_paid = sum((inst.paid_amount for inst in current_schedule), ZERO)
    if total_paid > ZERO:
        raise PlanChangeError(
            f"Plan change rejected: payments totaling {total_paid} have already been recorded."
        )

    target_plan = PlanType.coerce(new_plan)
    if is_mid_year:
        new_fee = calculate_mid_year_fee(
            student_or_id=student_or_id,
            fee_source=fee_source,
            admission_date=admission_date,
            concession=concession,
            plan=target_plan,
            academic_year=academic_year,
            grade=grade,
            include_admission_fee=include_admission_fee,
            admission_fee=admission_fee,
            calendar=calendar,
        )
    else:
        new_fee = calculate_annual_fee(
            student_or_id=student_or_id,
            fee_source=fee_source,
            concession=concession,
            plan=target_plan,
            grade=grade,
            include_admission_fee=include_admission_fee,
            admission_fee=admission_fee,
        )

    new_schedule = generate_installment_schedule(
        new_fee,
        plan=target_plan,
        academic_year=academic_year,
        monthly_due_day=monthly_due_day,
    )
    return new_fee, new_schedule


def evaluate_installment_status(
    installment: Installment,
    *,
    as_of_date: DateInput,
) -> InstallmentStatus:
    """Determine installment status as of an explicit `as_of_date` (no system clock)."""
    if installment.status == InstallmentStatus.VOID:
        return InstallmentStatus.VOID
    as_of = parse_iso_date(as_of_date, field_name="as_of_date")
    if installment.balance_due <= ZERO:
        return InstallmentStatus.PAID
    if as_of > installment.due_date:
        return InstallmentStatus.OVERDUE
    if installment.paid_amount > ZERO:
        return InstallmentStatus.PARTIALLY_PAID
    return InstallmentStatus.PENDING


def serialize_schedule_for_payments(
    schedule: Sequence[Installment],
    *,
    as_of_date: DateInput,
) -> list[dict[str, Any]]:
    """Export schedule entries as stable payloads for Axilia's payment module."""
    as_of = parse_iso_date(as_of_date, field_name="as_of_date")
    output: list[dict[str, Any]] = []
    for inst in schedule:
        row = inst.to_dict()
        row["status"] = evaluate_installment_status(inst, as_of_date=as_of).value
        row["as_of_date"] = as_of.isoformat()
        output.append(row)
    return output
