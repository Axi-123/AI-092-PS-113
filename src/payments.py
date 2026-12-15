"""BR-07 settlement against outstanding fee lines supplied by the schedule owner."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Iterable, Literal, Protocol

Group = Literal["late_fee", "tuition", "other", "addon"]
ZERO = Decimal("0")


class DueLine(Protocol):
    student_id: str
    installment_id: str
    due_date: date
    group: Group
    head: str
    outstanding: Decimal


@dataclass(frozen=True)
class Payment:
    payment_id: str
    student_id: str
    payment_date: date
    amount: Decimal
    method: str = "UNSPECIFIED"

    def validate(self):
        if not all(isinstance(v, str) and v.strip() for v in (self.payment_id, self.student_id)):
            raise ValueError("Payment and student IDs are required")
        if type(self.payment_date) is not date:
            raise ValueError("Expected payment date")
        if self.method not in ("UNSPECIFIED", "CASH", "ONLINE", "CHEQUE"):
            raise ValueError("Unknown payment method")
        if not isinstance(self.amount, Decimal) or not self.amount.is_finite() or self.amount <= ZERO:
            raise ValueError("Payment must be a finite positive Decimal")


@dataclass(frozen=True)
class BalanceChange:
    installment_id: str
    head: str
    applied: Decimal
    remaining: Decimal


@dataclass(frozen=True)
class Settlement:
    changes: tuple[BalanceChange, ...]
    advance_credit: Decimal


@dataclass(frozen=True)
class Receipt(Settlement):
    payment: Payment
    opening_credit: Decimal


class PaymentLedger:
    """One in-memory register shared across students in a serial command run."""

    def __init__(self):
        self._receipts: dict[str, Receipt] = {}
        self._credits: dict[str, Decimal] = {}

    def record(self, payment: Payment, lines: Iterable[DueLine]) -> Receipt:
        payment.validate()
        if payment.payment_id in self._receipts:
            raise ValueError("Duplicate payment ID")
        opening = self._credits.get(payment.student_id, ZERO)
        result = self._allocate(payment.student_id, payment.payment_date, opening + payment.amount, lines)
        receipt = Receipt(result.changes, result.advance_credit, payment, opening)
        self._receipts[payment.payment_id] = receipt
        self._credits[payment.student_id] = receipt.advance_credit
        return receipt

    def apply_credit(self, student_id: str, as_of: date, lines: Iterable[DueLine]) -> Settlement:
        """Called by the schedule owner when an installment matures."""
        result = self._allocate(student_id, as_of, self._credits.get(student_id, ZERO), lines)
        self._credits[student_id] = result.advance_credit
        return result

    @staticmethod
    def _allocate(student_id, as_of, funds, lines) -> Settlement:
        rank = {"late_fee": 0, "tuition": 1, "other": 2, "addon": 3}
        matured = [line for line in lines if line.student_id == student_id and line.due_date <= as_of]
        # Stable sort retains supplied priority for equal dates and fee heads.
        installment_order = {}
        seen = set()
        for line in matured:
            key = (line.installment_id, line.head)
            if key in seen or line.group not in rank:
                raise ValueError("Duplicate fee line or unknown allocation group")
            seen.add(key)
            installment_order.setdefault(line.installment_id, len(installment_order))
            balance = line.outstanding
            if not isinstance(balance, Decimal) or not balance.is_finite() or balance < ZERO:
                raise ValueError("Outstanding balance must be a finite nonnegative Decimal")

        matured.sort(key=lambda line: (line.group != "late_fee", line.due_date,
                                       installment_order[line.installment_id], rank[line.group]))
        changes = []
        for line in matured:
            if not funds:
                break
            applied = min(funds, line.outstanding)
            if applied:
                changes.append(BalanceChange(line.installment_id, line.head, applied, line.outstanding - applied))
                funds -= applied
        return Settlement(tuple(changes), funds)
