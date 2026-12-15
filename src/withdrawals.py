"""BR-09 financial statement for an effective withdrawal, using actual term payments."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .payments import ZERO


@dataclass(frozen=True)
class TermTuition:
    start: date
    charged: Decimal
    paid: Decimal


@dataclass(frozen=True)
class Withdrawal:
    student_id: str
    notice: date
    effective: date
    terms: tuple[TermTuition, ...]
    deposit_held: Decimal = ZERO
    verified_damages: Decimal = ZERO


@dataclass(frozen=True)
class Clearance:
    tuition_refund: Decimal
    cancelled_unpaid_tuition: Decimal
    deposit_refund_due: Decimal
    outstanding: Decimal

    @property
    def tc_status(self):
        return "ISSUED" if self.outstanding == ZERO else "BLOCKED"

    @property
    def releasable_deposit(self):
        return self.deposit_refund_due if self.outstanding == ZERO else ZERO


def settle_withdrawal(request: Withdrawal, retained_dues: Decimal, *, damages_paid: Decimal = ZERO) -> Clearance:
    """retained_dues includes all collectible dues after future tuition cancellation.

    Supply term tuition payments net of any reversals. Deposit is settled independently.
    Compute an entitlement, not a cash disbursement (repeat reads are idempotent).
    """
    if type(request.notice) is not date or type(request.effective) is not date or request.notice > request.effective:
        raise ValueError("Invalid notice or withdrawal date")
    starts = [term.start for term in request.terms]
    if not starts or any(type(start) is not date for start in starts) or len(set(starts)) != len(starts):
        raise ValueError("Expected a complete calendar with distinct term starts")
    amounts = [damages_paid, retained_dues, request.deposit_held, request.verified_damages]
    amounts.extend(amount for term in request.terms for amount in (term.charged, term.paid))
    if any(not isinstance(x, Decimal) or not x.is_finite() or x < ZERO for x in amounts):
        raise ValueError("Expected finite nonnegative Decimal balances")
    refund = cancelled = ZERO
    for term in request.terms:
        if term.paid > term.charged:
            raise ValueError("Term tuition paid exceeds charge")
        if term.start > request.effective and (term.start - request.notice).days >= 30:
            refund += term.paid
            cancelled += term.charged - term.paid
    difference = request.deposit_held - request.verified_damages
    excess = max(ZERO, -difference)
    if damages_paid > excess:
        raise ValueError("Damage payment exceeds excess damages")
    return Clearance(refund, cancelled, max(ZERO, difference), retained_dues + excess - damages_paid)
