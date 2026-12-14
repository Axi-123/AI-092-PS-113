"""BR-06 calendar-date assessment for a single installment.

Supply balances as of the assessment date. For a cleared principal supply its
effective settlement date, including for on-time payments. BR-06 does not
specify posting versus receipt dates or intraday ordering. The ledger supplies
the effective date. The BR-06 example counts the payment day. For a payment
being allocated, assess first, then apply the BR-07 receipt to the balances.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Iterable

from .payments import Group, ZERO


@dataclass
class LateFeeLine:
    """Current BR-07 DueLine snapshot. Replace the previous line on reassessment."""

    student_id: str
    installment_id: str
    due_date: date
    outstanding: Decimal
    group: Group = field(default="late_fee", init=False)
    head: str = field(default="late_fee", init=False)


@dataclass(frozen=True)
class Assessment:
    fee_line: LateFeeLine
    accrued: Decimal
    overdue_days: int

    @property
    def is_overdue(self) -> bool:
        return self.overdue_days > 0


@dataclass(frozen=True)
class Eligibility:
    is_defaulter: bool

    @property
    def hall_ticket(self) -> str:
        return "WITHHELD" if self.is_defaulter else "ACTIVE"


def student_eligibility(student_id: str, assessments: Iterable[Assessment]) -> Eligibility:
    """Use current installment assessments from the same assessment date."""
    return Eligibility(any(item.fee_line.student_id == student_id and item.overdue_days > 60
                           for item in assessments))


def assess_installment(student_id: str, installment_id: str, due_date: date,
                       as_of: date, unpaid_principal: Decimal, *,
                       late_fees_paid: Decimal = ZERO,
                       principal_settled_on: date | None = None) -> Assessment:
    """Compute cumulative fees and the unpaid portion available for allocation.

    Principal includes all non-penalty heads. BR-06 does not separately address
    penalty-only arrears. Return outstanding fees as dues for eligibility while
    stopping daily accrual when the underlying principal clears.
    """
    for amount in (unpaid_principal, late_fees_paid):
        if not isinstance(amount, Decimal) or not amount.is_finite() or amount < ZERO:
            raise ValueError("Balances must be finite nonnegative Decimals")
    if (unpaid_principal == ZERO) != (principal_settled_on is not None):
        raise ValueError("Supply the settlement date for cleared principal only")
    if principal_settled_on is not None and principal_settled_on > as_of:
        raise ValueError("Settlement date exceeds the snapshot date")

    days_to_accrue = ((principal_settled_on or as_of) - due_date).days
    grace = 7 if due_date.month == 4 else 0
    accrued = min(Decimal("1500"), Decimal("50") * max(0, days_to_accrue - grace))
    if late_fees_paid > accrued:
        raise ValueError("Late fees paid exceed accrued fees for this snapshot")
    outstanding = accrued - late_fees_paid
    overdue_days = max(0, (as_of - due_date).days) if unpaid_principal or outstanding else 0
    line = LateFeeLine(student_id, installment_id, due_date, outstanding)
    return Assessment(line, accrued, overdue_days)
