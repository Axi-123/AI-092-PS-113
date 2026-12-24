"""Read-only BR-06/BR-07 reports at close of the assessment date.

Aveepsa's adapter supplies original matured demand lines (DueLine.outstanding
at issuance, before payments), unique by student, installment and head. Supply
the schedule version effective on the requested date if rates have changed.

The settlement owner supplies the complete dated journal, including apply_credit
results when advances roll forward. Payment entries retain their original
Receipt. Credit-only entries need an explicit date and student because Settlement
does not store either. Sequence is the caller's actual posting order within
each student's day; the business rules do not define an intraday tie-breaker.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Iterable

from .late_fees import assess_installment, student_eligibility
from .withdrawals import Clearance, settle_withdrawal
from .payments import DueLine, Receipt, Settlement, ZERO


@dataclass(frozen=True)
class Posting:
    student_id: str
    day: date
    sequence: int
    settlement: Settlement
    cancellation: bool = False

    @classmethod
    def payment(cls, receipt: Receipt, sequence: int):
        payment = receipt.payment
        return cls(payment.student_id, payment.payment_date, sequence, receipt)


@dataclass(frozen=True)
class Table:
    columns: tuple[str, ...]
    rows: tuple[tuple, ...]

    def console(self) -> str:
        return "\n".join(" | ".join(map(str, row)) for row in (self.columns, *self.rows))


@dataclass(frozen=True)
class StudentLedger:
    student_id: str
    as_of: date
    balances: Table
    transactions: Table
    advance_credit: Decimal
    outstanding: Decimal
    clearance: Clearance | None = None

    def console(self) -> str:
        lines = [f"{self.student_id} as of {self.as_of}", self.balances.console(),
                 self.transactions.console(),
                 f"Advance credit {self.advance_credit:.2f} | Outstanding {self.outstanding:.2f}"]
        if self.clearance:
            result = self.clearance
            lines.append(f"TC {result.tc_status} | Tuition refund {result.tuition_refund:.2f} | "
                         f"Cancelled tuition {result.cancelled_unpaid_tuition:.2f} | "
                         f"Deposit releasable {result.releasable_deposit:.2f}")
        return "\n".join(lines)


class Reports:
    def __init__(self, as_of: date, demands: Iterable[DueLine], postings: Iterable[Posting], *, reversals=(), withdrawals=None, hostel_exits=None):
        self._hostel_exits = hostel_exits or {}
        self._reversals = reversals
        self._withdrawals = withdrawals or {}
        self.as_of = as_of
        self.deferred_revisions = Table(("revision", "requested", "rate", "academic_year"), ())
        self._demands = defaultdict(dict)
        self._journal = defaultdict(list)
        for line in demands:
            if line.due_date > as_of:
                continue
            key = (line.installment_id, line.head)
            heads = self._demands[line.student_id]
            if key in heads or line.group == "late_fee" or line.head == "late_fee":
                raise ValueError("Supply each original principal head once")
            if not isinstance(line.outstanding, Decimal) or not line.outstanding.is_finite() or line.outstanding < ZERO:
                raise ValueError("Demand must be a finite nonnegative Decimal")
            heads[key] = line
        seen = set()
        payment_ids = set()
        for entry in postings:
            if entry.day > as_of:
                continue
            if isinstance(entry.settlement, Receipt):
                payment = entry.settlement.payment
                payment.validate()
                if payment.payment_id in payment_ids:
                    raise ValueError("Duplicate journal payment")
                payment_ids.add(payment.payment_id)
            key = (entry.student_id, entry.day, entry.sequence)
            if key in seen:
                raise ValueError("Ambiguous journal sequence")
            seen.add(key)
            self._journal[entry.student_id].append(entry)
        self._students = sorted(self._demands.keys() | self._journal.keys() | self._withdrawals.keys())

    def _snapshot(self, student_id):
        paid = defaultdict(lambda: ZERO)
        cancelled = defaultdict(lambda: ZERO)
        principal_payment_day = {}
        transactions = []
        credit = ZERO
        for entry in sorted(self._journal.get(student_id, ()), key=lambda e: (e.day, e.sequence)):
            event = entry.settlement
            credit = event.advance_credit
            if isinstance(event, Receipt):
                payment = event.payment
                if (payment.student_id, payment.payment_date) != (student_id, entry.day):
                    raise ValueError("Receipt and posting disagree")
                kind, reference, amount = "payment", payment.payment_id, payment.amount
            else:
                kind, reference, amount = "credit application", "", ZERO
            if entry.cancellation:
                kind = "withdrawal adjustment"
            transactions.append((entry.day, kind, reference, "", "", amount, credit))
            for change in event.changes:
                totals = cancelled if entry.cancellation else paid
                totals[change.installment_id, change.head] += change.applied
                if change.head != "late_fee":
                    principal_payment_day[change.installment_id] = entry.day
                transactions.append((entry.day, "tuition cancellation" if entry.cancellation else "allocation", reference, change.installment_id,
                                     change.head, change.applied, credit))

        groups = defaultdict(list)
        for line in self._demands.get(student_id, {}).values():
            groups[line.due_date, line.installment_id].append(line)
        balances, assessments, demands = [], [], []
        for (due, installment), heads in sorted(groups.items()):
            principal = ZERO
            for line in sorted(heads, key=lambda item: item.head):
                applied = paid.pop((installment, line.head), ZERO)
                charged = line.outstanding - cancelled[installment, line.head]
                remaining = charged - applied
                if remaining < ZERO:
                    raise ValueError("Allocations exceed original demand")
                principal += remaining
                balances.append((due, installment, line.head, charged, applied, remaining))
            if installment.startswith(("bounce/", "damages/")) or all(h.head in ("hostel_deposit", "hostel_recovery", "admission_fee") for h in heads):
                if principal:
                    demands.append((student_id, installment, due, principal))
                continue
            fee_paid = paid.pop((installment, "late_fee"), ZERO)
            result = assess_installment(student_id, installment, due, self.as_of, principal,
                                        late_fees_paid=fee_paid, principal_settled_on=(
                                            None if principal else principal_payment_day.get(installment, due)))
            assessments.append(result)
            fee = result.fee_line.outstanding
            balances.append((due, installment, "late_fee", result.accrued, fee_paid, fee))
            if principal + fee:
                demands.append((student_id, installment, due, principal + fee))
        if paid:
            raise ValueError("Allocation references a missing matured demand")
        for payment, reversal in self._reversals:
            if payment.student_id == student_id:
                transactions.extend([
                    (payment.payment_date, "original cheque", payment.payment_id, "", "", payment.amount, ""),
                    (payment.payment_date, "reversal", reversal.event_id, "", payment.payment_id, -payment.amount, ""),
                ])
        exit_record = self._hostel_exits.get(student_id)
        if exit_record and exit_record.withdrawal_date <= self.as_of:
            held = sum((row[4] for row in balances if row[2] == "hostel_deposit"), ZERO)
            refundable = max(ZERO, held - exit_record.damages_deducted)
            transactions.append((exit_record.withdrawal_date, "hostel refund due", "", "",
                                 "hostel_deposit", refundable, ""))
        transactions.sort(key=lambda row: row[0])
        outstanding = sum((row[-1] for row in demands), ZERO)
        clearance = None
        if student_id in self._withdrawals:
            request = self._withdrawals[student_id]
            damage_rows = [row for row in balances if row[1].startswith("damages/")]
            damage_due = sum((row[-1] for row in damage_rows), ZERO)
            damage_paid = sum((row[4] for row in damage_rows), ZERO)
            clearance = settle_withdrawal(request, outstanding - damage_due, damages_paid=damage_paid)
        ledger = StudentLedger(student_id, self.as_of,
                               Table(("due", "installment", "head", "charged", "paid", "outstanding"), tuple(balances)),
                               Table(("date", "event", "payment_id", "installment", "head", "amount", "closing_credit"),
                                     tuple(transactions)), credit, outstanding, clearance)
        return ledger, demands, assessments

    def student_ledger(self, student_id: str) -> StudentLedger:
        return self._snapshot(student_id)[0]

    def fee_demand(self) -> Table:
        rows = [row for student in self._students for row in self._snapshot(student)[1]]
        return Table(("student", "installment", "due", "outstanding"), tuple(rows))

    def defaulters(self) -> Table:
        rows = []
        for student in self._students:
            ledger, _, assessments = self._snapshot(student)
            status = student_eligibility(student, assessments)
            if status.is_defaulter:
                rows.append((student, "DEFAULTER", status.hall_ticket, ledger.outstanding))
        return Table(("student", "status", "hall_ticket", "total_outstanding"), tuple(rows))
