"""Week 2 adapters for original full-year schedules and dated payment replay."""

from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from typing import Iterable

from .addons import attach_addons_to_schedule
from .concessions import HUNDRED, concession_profile
from .fees import calculate_annual_fee, get_fee_card
from .installments import generate_installment_schedule
from .models import ConcessionResult, Installment, InstallmentStatus
from .payments import Group, Payment, PaymentLedger, ZERO
from .reports import Posting, Reports


def enrolled_schedule(registry, student_id, fee_cards, plan, assessment_date,
                      academic_year, addon_charges=()):
    """Build a full-year schedule from the active enrollment and its grade card."""
    student = registry.get(student_id)
    profile = concession_profile(registry, student_id, assessment_date)
    card = get_fee_card(fee_cards, student.grade)
    concession = ConcessionResult(student_id, profile.category_pct / HUNDRED,
                                  profile.sibling_pct / HUNDRED,
                                  profile.tuition_discount_pct / HUNDRED)
    if profile.other_heads_discount_pct:
        payable = 1 - profile.other_heads_discount_pct / HUNDRED
        card = replace(card, **{head: getattr(card, head) * payable
                                for head in ("development", "lab", "activity", "exam")})
    fee = calculate_annual_fee(student_id, card, concession, plan)
    schedule = generate_installment_schedule(fee, academic_year=academic_year)
    return fee, attach_addons_to_schedule(schedule, addon_charges)


@dataclass(frozen=True)
class Demand:
    student_id: str
    installment_id: str
    due_date: date
    group: Group
    head: str
    outstanding: Decimal


def integrated_reports(schedule: Iterable[Installment], payments: Iterable[Payment], as_of: date):
    """Replay original demands and effective payments through close of day.

    Include bookings effective for this schedule version. Supply same-day payments
    in posting order. Prior paid totals alone cannot reconstruct BR-07 allocations.
    """
    demands = []
    maturities = defaultdict(set)
    for item in schedule:
        if item.due_date > as_of or item.status == InstallmentStatus.VOID:
            continue
        if item.paid_amount or item.late_fee_due:
            raise ValueError("Replay requires original demands and a payment history")
        maturities[item.due_date].add(item.student_id)
        for head, amount in (("tuition", item.tuition_due), ("other", item.other_heads_due),
                             ("addon", item.add_ons_due)):
            demands.append(Demand(item.student_id, item.installment_id, item.due_date, head, head, amount))

    receipts = defaultdict(list)
    for payment in payments:
        if payment.payment_date <= as_of:
            receipts[payment.payment_date].append(payment)
    ledger = PaymentLedger()
    journal = []
    credits = {}

    def balances(student, day):
        snapshot = Reports(day, demands, journal).student_ledger(student)
        return [Demand(student, installment, due, head, head, remaining)
                for due, installment, head, _, _, remaining in snapshot.balances.rows]

    for day in sorted(maturities.keys() | receipts.keys()):
        for student in sorted(maturities[day]):
            if credits.get(student, ZERO):
                settlement = ledger.apply_credit(student, day, balances(student, day))
                journal.append(Posting(student, day, len(journal), settlement))
                credits[student] = settlement.advance_credit
        for payment in receipts[day]:
            receipt = ledger.record(payment, balances(payment.student_id, day))
            journal.append(Posting.payment(receipt, len(journal)))
            credits[payment.student_id] = receipt.advance_credit
    return Reports(as_of, demands, journal)
