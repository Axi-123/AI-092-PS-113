from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace

import pytest

from src.payments import Payment, PaymentLedger

TODAY = date(2026, 9, 10)


def line(month, group, amount, head=None, student="s"):
    return SimpleNamespace(student_id=student, installment_id=str(month),
                           due_date=date(2026, month, 10), group=group,
                           head=head or group, outstanding=D(amount))


def pay(amount, key="p"):
    return Payment(key, "s", TODAY, D(amount))


def test_partial_payment():
    dues = [line(8, "addon", "2000"), line(8, "other", "3000"),
            line(8, "tuition", "10000"), line(8, "late_fee", "500")]
    receipt = PaymentLedger().record(pay("11000"), dues)
    assert [(x.head, x.applied, x.remaining) for x in receipt.changes] == [
        ("late_fee", 500, 0), ("tuition", 10000, 0), ("other", 500, 2500)]
    assert receipt.advance_credit == 0


def test_late_fees_first_then_oldest_installment():
    dues = [line(month, group, "10") for month in (9, 8)
            for group in ("addon", "other", "tuition", "late_fee")]
    changes = PaymentLedger().record(pay("55"), dues).changes
    assert [(x.installment_id, x.head) for x in changes] == [
        ("8", "late_fee"), ("9", "late_fee"), ("8", "tuition"),
        ("8", "other"), ("8", "addon"), ("9", "tuition")]
    assert changes[-1].remaining == 5


def test_overpayment_rolls_forward_at_maturity():
    ledger = PaymentLedger()
    future = line(10, "tuition", "20")
    dues = [future, line(9, "tuition", "10"), line(8, "tuition", "100", student="other")]
    assert ledger.record(pay("35.50"), dues).advance_credit == D("25.50")
    result = ledger.apply_credit("s", future.due_date, [future])
    assert result.changes[0].applied == 20
    assert result.advance_credit == D("5.50")


def test_duplicate_rejected_without_crediting_twice():
    ledger = PaymentLedger()
    ledger.record(pay("10"), [])
    with pytest.raises(ValueError, match="Duplicate"):
        ledger.record(pay("10"), [])
    assert ledger.record(pay("1", "next"), []).advance_credit == 11


@pytest.mark.parametrize("amount", [D("0"), D("-1"), D("NaN"), D("Infinity"), 10.5])
def test_invalid_amount_does_not_consume_id(amount):
    ledger = PaymentLedger()
    with pytest.raises(ValueError):
        ledger.record(Payment("p", "s", TODAY, amount), [])
    assert ledger.record(pay("1"), []).advance_credit == 1
