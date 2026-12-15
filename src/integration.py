"""Integration adapters for original full-year schedules and dated payment replay."""

from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from typing import Iterable

from .addons import attach_addons_to_schedule
from .cheque_bounce import BOUNCE_CHARGE, effective_payments
from .withdrawals import settle_withdrawal
from .concessions import concession_result
from .demand_bundle import (
    StudentDemandBundle, build_student_demand_bundle, FeeRevisionEvent, FeeRevisionResult,
    RerankAdjustmentResult, TermTuitionRefundEstimate, apply_fee_revision,
    apply_sibling_rerank_adjustment, calculate_refundable_term_tuition,
)
from .fees import calculate_annual_fee, get_fee_card
from .installments import generate_installment_schedule
from .models import Installment, InstallmentStatus
from .payments import BalanceChange, Group, Payment, PaymentLedger, Settlement, ZERO
from .reports import Posting, Reports


def enrolled_schedule(registry, student_id, fee_cards, plan, assessment_date,
                      academic_year, addon_charges=()):
    """Build a full-year schedule from the active enrollment and its grade card."""
    student = registry.get(student_id)
    concession = concession_result(registry, student_id, assessment_date)
    card = get_fee_card(fee_cards, student.grade)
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
    term_start: date | None = None


def integrated_reports(schedule: Iterable[Installment], payments: Iterable[Payment], as_of: date, *, itemized=None, **events):
    """Replay original demands and effective payments through close of day.

    Include bookings effective for this schedule version. Supply same-day payments
    in posting order. Prior paid totals alone cannot reconstruct BR-07 allocations.
    """
    demands = []
    for item in schedule:
        if item.due_date > as_of or item.status == InstallmentStatus.VOID:
            continue
        if item.paid_amount or item.late_fee_due:
            raise ValueError("Replay requires original demands and a payment history")
        if itemized is not None:
            detail = tuple(itemized[item.student_id, item.installment_id])
            for group, expected in (("tuition", item.tuition_due), ("other", item.other_heads_due),
                                    ("addon", item.add_ons_due)):
                if sum((d.outstanding for d in detail if d.group == group), ZERO) != expected:
                    raise ValueError("Itemized amounts disagree with schedule")
            if any((d.student_id, d.installment_id, d.due_date) !=
                   (item.student_id, item.installment_id, item.due_date) for d in detail):
                raise ValueError("Itemized line belongs to a different installment")
            demands.extend(detail)
            continue
        for head, amount in (("tuition", item.tuition_due), ("other", item.other_heads_due),
                             ("addon", item.add_ons_due)):
            demands.append(Demand(item.student_id, item.installment_id, item.due_date, head, head, amount))

    return financial_reports(demands, payments, as_of, **events)


def financial_reports(demands, payments, as_of, *, bounces=(), withdrawals=(), hostel_exits=None):
    """Replay itemized original demand lines. Optional term_start identifies tuition
    attributable to an unstarted term. Use the schedule effective at the cutoff."""
    if type(as_of) is not date:
        raise ValueError("Expected assessment date")
    payments, reversals = effective_payments(payments, bounces, as_of)
    requests = {}
    for request in withdrawals:
        settle_withdrawal(request, ZERO)
        if request.effective <= as_of:
            if request.student_id in requests:
                raise ValueError("Repeated withdrawal")
            requests[request.student_id] = request

    term_heads = defaultdict(list)
    cancellations = defaultdict(list)
    lines = []
    groups = {}
    dates = {}
    seen = set()
    maturities = defaultdict(set)
    for line in demands:
        if type(line.due_date) is not date or line.group not in ("tuition", "other", "addon"):
            raise ValueError("Invalid original demand")
        identity = (line.student_id, line.installment_id)
        if not all(isinstance(x, str) and x.strip() for x in (*identity, line.head)):
            raise ValueError("Missing demand identifier")
        if dates.setdefault(identity, line.due_date) != line.due_date:
            raise ValueError("Conflicting installment dates")
        if (*identity, line.head) in seen or line.head == "late_fee":
            raise ValueError("Duplicate or reserved demand head")
        seen.add((*identity, line.head))
        if not isinstance(line.outstanding, Decimal) or not line.outstanding.is_finite() or line.outstanding < ZERO:
            raise ValueError("Invalid original amount")
        if line.installment_id.startswith(("bounce/", "damages/")):
            raise ValueError("Reserved installment ID")
        request = requests.get(line.student_id)
        start = getattr(line, "term_start", None)
        if request and line.group == "tuition" and start:
            if start not in {term.start for term in request.terms}:
                raise ValueError("Tuition line references a term outside the withdrawal calendar")
            term_heads[line.student_id, start].append(line)
            if start > request.effective and (start - request.notice).days >= 30:
                if line.due_date > request.effective:
                    continue
                cancellations[request.effective].append(line)
        lines.append(line)
    for request in requests.values():
        excess = settle_withdrawal(request, ZERO).outstanding
        if excess:
            lines.append(Demand(request.student_id, "damages/" + request.student_id, request.effective,
                                "other", "excess_damages", excess))
    for payment, event in reversals:
        lines.append(Demand(payment.student_id, "bounce/" + event.event_id, event.notified_on,
                            "other", "cheque_bounce_charge", BOUNCE_CHARGE))
    for line in lines:
        groups[line.student_id, line.installment_id, line.head] = line.group
        if line.due_date <= as_of:
            maturities[line.due_date].add(line.student_id)
    demands = lines
    receipts = defaultdict(list)
    for payment in payments:
        if payment.payment_date <= as_of:
            receipts[payment.payment_date].append(payment)
    ledger = PaymentLedger()
    journal = []
    credits = {}

    def balances(student, day):
        snapshot = Reports(day, demands, journal).student_ledger(student)
        return [Demand(student, installment, due, groups.get((student, installment, head), "late_fee"), head, remaining)
                for due, installment, head, _, _, remaining in snapshot.balances.rows]

    for day in sorted(maturities.keys() | receipts.keys() | cancellations.keys()):
        for student in sorted(maturities[day]):
            if credits.get(student, ZERO):
                settlement = ledger.apply_credit(student, day, balances(student, day))
                journal.append(Posting(student, day, len(journal), settlement))
                credits[student] = settlement.advance_credit
        for payment in receipts[day]:
            receipt = ledger.record(payment, balances(payment.student_id, day))
            journal.append(Posting.payment(receipt, len(journal)))
            credits[payment.student_id] = receipt.advance_credit
        for line in cancellations[day]:
            current = balances(line.student_id, day)
            match = next(d for d in current if (d.installment_id, d.head) == (line.installment_id, line.head))
            if match.outstanding:
                change = BalanceChange(line.installment_id, line.head, match.outstanding, ZERO)
                settlement = Settlement((change,), credits.get(line.student_id, ZERO))
                journal.append(Posting(line.student_id, day, len(journal), settlement, cancellation=True))
    # Receipts from the corrected replay supersede a stale term-paid snapshot.
    for student, request in requests.items():
        allocations = defaultdict(lambda: ZERO)
        for posting in journal:
            if posting.student_id == student and posting.day <= request.effective and not posting.cancellation:
                for change in posting.settlement.changes:
                    allocations[change.installment_id, change.head] += change.applied
        terms = []
        for term in request.terms:
            detail = term_heads[student, term.start]
            if detail:
                if sum((d.outstanding for d in detail), ZERO) != term.charged:
                    raise ValueError("Mapped tuition must reconcile to the whole term")
                amount = sum((allocations[d.installment_id, d.head] for d in detail), ZERO)
                term = replace(term, paid=amount)
            terms.append(term)
        requests[student] = replace(request, terms=tuple(terms))
    return Reports(as_of, demands, journal, reversals=reversals, withdrawals=requests, hostel_exits=hostel_exits)
