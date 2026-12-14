from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from src.late_fees import assess_installment, student_eligibility
from src.payments import Payment, PaymentLedger


@pytest.mark.parametrize("month,days,fee", [
    (4, 0, 0), (4, 7, 0), (4, 8, 50), (4, 37, 1500),
    (8, -1, 0), (8, 1, 50), (8, 29, 1450), (8, 30, 1500), (8, 51, 1500),
])
def test_daily_assessment(month, days, fee):
    due = date(2026, month, 10)
    assessment = assess_installment("s", "i", due, due + timedelta(days=days), D("800"))
    assert assessment.accrued == assessment.fee_line.outstanding == D(fee)
    assert assessment.is_overdue == (days > 0)


def test_partial_payment_and_reassessment():
    due = date(2026, 8, 10)
    first = assess_installment("s", "i", due, date(2026, 8, 11), D("100"))
    payment = Payment("p", "s", date(2026, 8, 11), D("20"))
    receipt = PaymentLedger().record(payment, [first.fee_line])
    paid = receipt.changes[0].applied
    next_day = assess_installment("s", "i", due, date(2026, 8, 12), D("100"), late_fees_paid=paid)
    assert next_day.accrued == 100
    assert next_day.fee_line.outstanding == 80


@pytest.mark.parametrize("days,defaulter", [(60, False), (61, True)])
def test_eligibility_uses_due_date_even_in_april(days, defaulter):
    due = date(2026, 4, 10)
    result = assess_installment("s", "i", due, due + timedelta(days=days), D("0.01"))
    eligibility = student_eligibility("s", [result])
    assert eligibility.is_defaulter == defaulter
    assert eligibility.hall_ticket == ("WITHHELD" if defaulter else "ACTIVE")
    assert not student_eligibility("other", [result]).is_defaulter


@pytest.mark.parametrize("day,fee", [(10, 0), (12, 100)])
def test_settled_installment_freezes_at_payment_date(day, fee):
    due = date(2026, 8, 10)
    result = assess_installment("s", "i", due, date(2026, 12, 1), D("0"),
                                principal_settled_on=date(2026, 8, day), late_fees_paid=D(fee))
    assert result.accrued == fee
    assert result.fee_line.outstanding == 0
    assert not result.is_overdue
    assert not student_eligibility("s", [result]).is_defaulter
