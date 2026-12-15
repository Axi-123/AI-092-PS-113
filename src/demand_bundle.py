"""Integration facade assembling Aveepsa's fee, installment, add-on, and revision pipeline."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Mapping, Optional, Sequence, Union

from src.addons import (
    AddOnAllocationPolicy,
    AddOnEvent,
    HostelAccount,
    HostelWithdrawalSettlement,
    RemovalProrationPolicy,
    TransportBooking,
    allocate_addons_with_audit,
    calculate_addon_schedule_charges,
    process_hostel_events,
    process_transport_events,
)
from src.fee_revisions import (
    FeeRevisionEvent,
    FeeRevisionResult,
    RerankAdjustmentResult,
    TermTuitionRefundEstimate,
    apply_fee_revision,
    apply_sibling_rerank_adjustment,
    calculate_refundable_term_tuition,
)
from src.fees import (
    ProrationCalendar,
    calculate_annual_fee,
    calculate_mid_year_fee,
)
from src.installments import (
    generate_installment_schedule,
    serialize_schedule_for_payments,
)
from src.models import (
    CalculatedFee,
    ConcessionResult,
    DateInput,
    FeeStructure,
    HostelRoomType,
    Installment,
    PlanType,
    Student,
    ZERO,
    parse_iso_date,
)


@dataclass(frozen=True)
class StudentDemandBundle:
    """Stable handoff bundle for Axilia's payment, late-fee, withdrawal, and report modules."""

    student_id: str
    academic_year: int
    as_of_date: str
    calculated_fee: CalculatedFee
    installments: list[Installment]
    serialized_schedule: list[dict[str, Any]]
    addon_audit: list[dict[str, Any]]
    hostel_security_deposit_held: Decimal
    hostel_security_deposit_due_now: Decimal
    hostel_settlements: list[HostelWithdrawalSettlement]

    def to_dict(self) -> dict[str, Any]:
        return {
            "student_id": self.student_id,
            "academic_year": self.academic_year,
            "as_of_date": self.as_of_date,
            "calculated_fee": self.calculated_fee.to_dict(),
            "installments": self.serialized_schedule,
            "addon_audit": self.addon_audit,
            "hostel_security_deposit_held": str(self.hostel_security_deposit_held),
            "hostel_security_deposit_due_now": str(self.hostel_security_deposit_due_now),
        }


def build_student_demand_bundle(
    student: Student,
    fee_cards: Mapping[str, FeeStructure],
    concession: Optional[Union[ConcessionResult, Mapping[str, Any]]],
    plan: Union[PlanType, str],
    *,
    academic_year: int = 2026,
    as_of_date: DateInput = "2026-04-01",
    is_mid_year: bool = False,
    include_admission_fee: Optional[bool] = None,
    calendar: ProrationCalendar = ProrationCalendar.BILLING_10,
    transport_rate_card: Optional[Mapping[str, Decimal]] = None,
    hostel_rates: Optional[Mapping[HostelRoomType, Decimal]] = None,
    addon_events: Sequence[AddOnEvent] = (),
    addon_policy: AddOnAllocationPolicy = AddOnAllocationPolicy.PERIOD_MATCH,
    removal_policy: RemovalProrationPolicy = RemovalProrationPolicy.HALF_ON_OR_BEFORE_15,
    revision_events: Sequence[FeeRevisionEvent] = (),
) -> StudentDemandBundle:
    """Run the full deterministic BR-12 precedence pipeline for one student."""
    as_of = parse_iso_date(as_of_date, field_name="as_of_date")
    if is_mid_year:
        inc_adm = True if include_admission_fee is None else include_admission_fee
        calc_fee = calculate_mid_year_fee(
            student,
            fee_cards,
            concession=concession,
            plan=plan,
            academic_year=academic_year,
            include_admission_fee=inc_adm,
            calendar=calendar,
        )
    else:
        inc_adm = False if include_admission_fee is None else include_admission_fee
        calc_fee = calculate_annual_fee(
            student,
            fee_cards,
            concession=concession,
            plan=plan,
            include_admission_fee=inc_adm,
        )

    schedule = generate_installment_schedule(
        calc_fee,
        plan=plan,
        academic_year=academic_year,
    )

    student_transport_events = [
        ev for ev in addon_events if ev.effective_date <= as_of and ev.student_id == student.student_id and ev.addon_type == "TRANSPORT"
    ]
    student_hostel_events = [
        ev for ev in addon_events if ev.effective_date <= as_of and ev.student_id == student.student_id and ev.addon_type == "HOSTEL"
    ]

    transport_bookings: list[TransportBooking] = (
        process_transport_events(
            student_transport_events,
            rate_card=transport_rate_card,
            removal_policy=removal_policy,
        )
        if student_transport_events
        else []
    )
    hostel_accounts: list[HostelAccount] = []
    hostel_settlements: list[HostelWithdrawalSettlement] = []
    if student_hostel_events:
        hostel_accounts, hostel_settlements = process_hostel_events(
            student_hostel_events,
            rates=hostel_rates,
            removal_policy=removal_policy,
        )

    addon_charges = calculate_addon_schedule_charges(
        academic_year=academic_year,
        transport_bookings=transport_bookings,
        hostel_accounts=hostel_accounts,
    )
    schedule_with_addons, addon_audit = allocate_addons_with_audit(
        schedule,
        addon_charges,
        policy=addon_policy,
    )

    applied_revs: frozenset[str] = frozenset()
    final_schedule = schedule_with_addons
    for rev in sorted(revision_events, key=lambda r: r.effective_date):
        if rev.effective_date > as_of:
            continue
        rev_res: FeeRevisionResult = apply_fee_revision(
            final_schedule,
            rev,
            applied_revision_ids=applied_revs,
        )
        final_schedule = rev_res.updated_schedule
        applied_revs = rev_res.applied_revision_ids

    deposit_held = (
        hostel_accounts[-1].security_deposit
        if hostel_accounts and hostel_accounts[-1].withdrawal_date is None
        else ZERO
    )
    deposit_due_now = sum((acc.security_deposit_due_now for acc in hostel_accounts), ZERO)
    serialized = serialize_schedule_for_payments(final_schedule, as_of_date=as_of)

    return StudentDemandBundle(
        student_id=student.student_id,
        academic_year=academic_year,
        as_of_date=as_of.isoformat(),
        calculated_fee=calc_fee,
        installments=final_schedule,
        serialized_schedule=serialized,
        addon_audit=addon_audit,
        hostel_security_deposit_held=deposit_held,
        hostel_security_deposit_due_now=deposit_due_now,
        hostel_settlements=hostel_settlements,
    )


__all__ = [
    "FeeRevisionEvent",
    "FeeRevisionResult",
    "RerankAdjustmentResult",
    "StudentDemandBundle",
    "TermTuitionRefundEstimate",
    "apply_fee_revision",
    "apply_sibling_rerank_adjustment",
    "build_student_demand_bundle",
    "calculate_refundable_term_tuition",
]
