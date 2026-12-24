"""Mid-year fee revisions (BR-11) and schedule adjustments for rerank (BR-02) & refunds (BR-09)."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Any, Collection, Mapping, Optional, Sequence, Union

from src.fees import ProrationCalendar, calculate_annual_fee, calculate_mid_year_fee
from src.installments import generate_installment_schedule
from src.models import (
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
    to_decimal,
)

MAX_IN_YEAR_REVISION_RATE = Decimal("0.10")


class RevisionApprovalError(ValueError):
    """Raised when a fee revision exceeding 10% lacks BOARD_APPROVED authorization."""


class DuplicateRevisionError(ValueError):
    """Raised when the same fee revision event ID is applied more than once."""


class RevisionTarget(str, Enum):
    """Fee heads affected by a BR-11 revision event."""

    TUITION_ONLY = "TUITION_ONLY"
    TUITION_AND_OTHER = "TUITION_AND_OTHER"


@dataclass(frozen=True)
class FeeRevisionEvent:
    """Dated fee revision event under BR-11."""

    revision_id: str
    effective_date: date
    revision_rate: Decimal
    board_approved: bool = False
    affected_heads: RevisionTarget = RevisionTarget.TUITION_AND_OTHER
    academic_year: int = 2026

    def __post_init__(self) -> None:
        if type(self.board_approved) is not bool:
            raise ValueError("board_approved requires a boolean")
        if not self.revision_id.strip():
            raise ValueError("FeeRevisionEvent.revision_id cannot be empty.")
        object.__setattr__(
            self,
            "effective_date",
            parse_iso_date(self.effective_date, field_name="effective_date"),
        )
        rate = to_decimal(self.revision_rate, field_name="revision_rate")
        if rate < ZERO:
            raise ValueError(f"revision_rate cannot be negative: {rate}")
        object.__setattr__(self, "revision_rate", rate)
        if not isinstance(self.affected_heads, RevisionTarget):
            object.__setattr__(
                self,
                "affected_heads",
                RevisionTarget(str(self.affected_heads).strip().upper()),
            )


@dataclass(frozen=True)
class RevisionDelta:
    """Per-installment monetary delta produced by a fee revision or rerank."""

    installment_id: str
    due_date: date
    tuition_delta: Decimal
    other_heads_delta: Decimal
    total_delta: Decimal


@dataclass(frozen=True)
class FeeRevisionResult:
    """Outcome of applying a BR-11 FeeRevisionEvent to an installment schedule."""

    revision_id: str
    effective_date: date
    revision_rate: Decimal
    board_approved: bool
    applied_scope: str  # "CURRENT_YEAR_FUTURE_INSTALLMENTS" or "NEXT_ACADEMIC_YEAR"
    scheduled_academic_year: int
    updated_schedule: list[Installment]
    deltas: tuple[RevisionDelta, ...]
    total_delta: Decimal
    applied_revision_ids: frozenset[str]


@dataclass(frozen=True)
class RerankAdjustmentResult:
    """Outcome of Ashwin's sibling rerank applied from the next unpaid future installment."""

    student_id: str
    effective_date: date
    new_combined_rate: Decimal
    updated_schedule: list[Installment]
    deltas: tuple[RevisionDelta, ...]
    total_tuition_delta: Decimal


@dataclass(frozen=True)
class TermTuitionRefundEstimate:
    """Refundable unstarted-term tuition input supplied to Axilia's withdrawal module (BR-09)."""

    student_id: str
    notice_date: date
    min_notice_days: int
    eligible_installment_ids: tuple[str, ...]
    qualifying_term_tuition: Decimal
    paid_tuition_refundable: Decimal
    non_refundable_other_heads: Decimal
    excluded_reasons: dict[str, str]


def apply_fee_revision(
    schedule: Sequence[Installment],
    event: FeeRevisionEvent,
    *,
    applied_revision_ids: Collection[str] = (),
) -> FeeRevisionResult:
    """Apply a BR-11 fee revision event to an installment schedule.

    Rules:
    - Duplicate revision_id is rejected with DuplicateRevisionError.
    - Revision > 10% without board_approved=True is rejected with RevisionApprovalError.
    - Revision > 10% with board_approved=True does not alter the current year's
      installments; it is scheduled for `event.academic_year + 1`.
    - Revision <= 10% updates ONLY future unpaid installments (`due_date > effective_date`,
      `paid_amount == 0`, `status == PENDING`), preserving due/paid history.
    """
    if event.revision_id in applied_revision_ids:
        raise DuplicateRevisionError(
            f"Fee revision {event.revision_id!r} has already been applied."
        )

    next_applied_ids = frozenset({*applied_revision_ids, event.revision_id})

    if event.revision_rate > MAX_IN_YEAR_REVISION_RATE:
        if not event.board_approved:
            raise RevisionApprovalError(
                f"Fee revision {event.revision_id!r} rate {event.revision_rate} exceeds 10% "
                "and requires board_approved=True (BR-11)."
            )
        return FeeRevisionResult(
            revision_id=event.revision_id,
            effective_date=event.effective_date,
            revision_rate=event.revision_rate,
            board_approved=event.board_approved,
            applied_scope="NEXT_ACADEMIC_YEAR",
            scheduled_academic_year=event.academic_year + 1,
            updated_schedule=list(schedule),
            deltas=(),
            total_delta=ZERO,
            applied_revision_ids=next_applied_ids,
        )

    updated: list[Installment] = []
    deltas: list[RevisionDelta] = []
    total_delta = ZERO

    for inst in schedule:
        is_future_unpaid = (
            inst.due_date > event.effective_date
            and inst.paid_amount == ZERO
            and inst.status == InstallmentStatus.PENDING
        )
        if not is_future_unpaid or event.revision_rate == ZERO:
            updated.append(inst)
            continue

        t_delta = round_currency(inst.tuition_due * event.revision_rate)
        o_delta = (
            round_currency(inst.other_heads_due * event.revision_rate)
            if event.affected_heads == RevisionTarget.TUITION_AND_OTHER
            else ZERO
        )
        inst_delta = round_currency(t_delta + o_delta)
        updated.append(
            replace(
                inst,
                tuition_due=round_currency(inst.tuition_due + t_delta),
                other_heads_due=round_currency(inst.other_heads_due + o_delta),
            )
        )
        deltas.append(
            RevisionDelta(
                installment_id=inst.installment_id,
                due_date=inst.due_date,
                tuition_delta=t_delta,
                other_heads_delta=o_delta,
                total_delta=inst_delta,
            )
        )
        total_delta = round_currency(total_delta + inst_delta)

    return FeeRevisionResult(
        revision_id=event.revision_id,
        effective_date=event.effective_date,
        revision_rate=event.revision_rate,
        board_approved=event.board_approved,
        applied_scope="CURRENT_YEAR_FUTURE_INSTALLMENTS",
        scheduled_academic_year=event.academic_year,
        updated_schedule=updated,
        deltas=tuple(deltas),
        total_delta=total_delta,
        applied_revision_ids=next_applied_ids,
    )


def apply_sibling_rerank_adjustment(
    schedule: Sequence[Installment],
    student_or_id: Union[Student, str],
    fee_source: Union[FeeStructure, Mapping[str, FeeStructure]],
    new_concession: Optional[Union[ConcessionResult, Mapping[str, Any]]],
    effective_date: DateInput,
    plan: Union[PlanType, str],
    *,
    academic_year: int = 2026,
    grade: Optional[str] = None,
    include_admission_fee: bool = False,
    admission_fee: Optional[DecimalInput] = None,
    is_mid_year: bool = False,
    admission_date: Optional[DateInput] = None,
    calendar: ProrationCalendar = ProrationCalendar.BILLING_10,
    monthly_due_day: int = 10,
) -> RerankAdjustmentResult:
    """Apply Ashwin's sibling rerank from the next future unpaid installment (BR-02, E04).

    No retroactive changes are made to past, same-day due, or already-paid installments.
    """
    eff_date = parse_iso_date(effective_date, field_name="effective_date")
    plan_enum = PlanType.coerce(plan)

    if is_mid_year:
        new_calc = calculate_mid_year_fee(
            student_or_id=student_or_id,
            fee_source=fee_source,
            admission_date=admission_date,
            concession=new_concession,
            plan=plan_enum,
            academic_year=academic_year,
            grade=grade,
            include_admission_fee=include_admission_fee,
            admission_fee=admission_fee,
            calendar=calendar,
        )
    else:
        new_calc = calculate_annual_fee(
            student_or_id=student_or_id,
            fee_source=fee_source,
            concession=new_concession,
            plan=plan_enum,
            grade=grade,
            include_admission_fee=include_admission_fee,
            admission_fee=admission_fee,
        )

    target_schedule = generate_installment_schedule(
        new_calc,
        plan=plan_enum,
        academic_year=academic_year,
        monthly_due_day=monthly_due_day,
    )
    target_by_id = {inst.installment_id: inst for inst in target_schedule}

    updated: list[Installment] = []
    deltas: list[RevisionDelta] = []
    total_tuition_delta = ZERO

    for idx, inst in enumerate(schedule):
        is_future_unpaid = (
            inst.due_date > eff_date
            and inst.paid_amount == ZERO
            and inst.status == InstallmentStatus.PENDING
        )
        target_inst = target_by_id.get(
            inst.installment_id,
            target_schedule[idx] if idx < len(target_schedule) else None,
        )
        if not is_future_unpaid or target_inst is None:
            updated.append(inst)
            continue

        t_delta = round_currency(target_inst.tuition_due - inst.tuition_due)
        updated.append(replace(inst, tuition_due=target_inst.tuition_due))
        if t_delta != ZERO:
            deltas.append(
                RevisionDelta(
                    installment_id=inst.installment_id,
                    due_date=inst.due_date,
                    tuition_delta=t_delta,
                    other_heads_delta=ZERO,
                    total_delta=t_delta,
                )
            )
            total_tuition_delta = round_currency(total_tuition_delta + t_delta)

    return RerankAdjustmentResult(
        student_id=new_calc.student_id,
        effective_date=eff_date,
        new_combined_rate=new_calc.combined_rate,
        updated_schedule=updated,
        deltas=tuple(deltas),
        total_tuition_delta=total_tuition_delta,
    )


def calculate_refundable_term_tuition(
    schedule: Sequence[Installment],
    notice_date: DateInput,
    *,
    min_notice_days: int = 30,
    exclude_last_term: bool = True,
) -> TermTuitionRefundEstimate:
    """Compute refundable tuition for qualifying unstarted terms (BR-09, E07 handoff to Axilia).

    - Full unstarted term qualifies only when `(term.due_date - notice_date).days >= min_notice_days`.
    - This legacy estimate excludes the final installment when `exclude_last_term=True` (BR-09).
    - Use withdrawals.settle_withdrawal with effective dates for actual BR-09 clearance.
    - Non-tuition heads (`other_heads_due`) are strictly non-refundable.
    """
    if not schedule:
        raise ValueError("Cannot compute term refund estimate on an empty schedule.")
    if min_notice_days < 0:
        raise ValueError(f"min_notice_days cannot be negative: {min_notice_days}")

    notice = parse_iso_date(notice_date, field_name="notice_date")
    ordered = sorted(schedule, key=lambda i: i.due_date)
    student_id = ordered[0].student_id

    eligible_ids: list[str] = []
    qualifying_tuition = ZERO
    paid_tuition_refundable = ZERO
    non_refundable_other = ZERO
    excluded_reasons: dict[str, str] = {}

    for idx, inst in enumerate(ordered):
        non_refundable_other = round_currency(non_refundable_other + inst.other_heads_due)
        is_last = idx == len(ordered) - 1
        days_before = (inst.due_date - notice).days

        if days_before <= 0:
            excluded_reasons[inst.installment_id] = "TERM_ALREADY_STARTED"
            continue
        if days_before < min_notice_days:
            excluded_reasons[inst.installment_id] = (
                f"INSUFFICIENT_NOTICE_{days_before}_DAYS"
            )
            continue
        if exclude_last_term and is_last:
            excluded_reasons[inst.installment_id] = "LAST_TERM_NO_REFUND"
            continue

        eligible_ids.append(inst.installment_id)
        qualifying_tuition = round_currency(qualifying_tuition + inst.tuition_due)
        # Under BR-07 waterfall: late_fee_due is settled first, then tuition_due.
        paid_after_late = max(ZERO, round_currency(inst.paid_amount - inst.late_fee_due))
        paid_to_tuition = min(inst.tuition_due, paid_after_late)
        paid_tuition_refundable = round_currency(paid_tuition_refundable + paid_to_tuition)

    return TermTuitionRefundEstimate(
        student_id=student_id,
        notice_date=notice,
        min_notice_days=min_notice_days,
        eligible_installment_ids=tuple(eligible_ids),
        qualifying_term_tuition=qualifying_tuition,
        paid_tuition_refundable=paid_tuition_refundable,
        non_refundable_other_heads=non_refundable_other,
        excluded_reasons=excluded_reasons,
    )
