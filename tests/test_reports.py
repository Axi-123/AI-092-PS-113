from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal as D

from src.payments import Payment, PaymentLedger
from src.reports import Posting, Reports


@dataclass
class Demand:
    student_id: str
    installment_id: str
    due_date: date
    outstanding: D
    head: str = "tuition"
    group: str = "tuition"


due = date(2026, 8, 10)


def test_partial_then_full_payment_with_historical_cutoff():
    item = Demand("s", "a", due, D("100"))
    allocator = PaymentLedger()
    first = allocator.record(Payment("p1", "s", due, D("20")), [item])
    tomorrow = due + timedelta(days=1)
    from src.late_fees import assess_installment
    fee = assess_installment("s", "a", due, tomorrow, D("80")).fee_line
    final = allocator.record(Payment("p2", "s", tomorrow, D("130")),
                             [fee, Demand("s", "a", due, D("80"))])
    journal = [Posting.payment(final, 1), Posting.payment(first, 1)]
    before = Reports(due, [item], journal)
    assert before.fee_demand().rows == (("s", "a", due, D("80")),)
    assert "p2" not in before.student_ledger("s").console()
    after = Reports(tomorrow + timedelta(days=90), [item], journal)
    ledger = after.student_ledger("s")
    assert ledger.balances.rows[-1] == (due, "a", "late_fee", 50, 50, 0)
    assert ledger.outstanding == 0
    assert not after.defaulters().rows and not after.fee_demand().rows


def test_advance_and_future_installment():
    item = Demand("s", "a", due, D("100"))
    early = due - timedelta(days=1)
    allocator = PaymentLedger()
    payment = Posting.payment(allocator.record(Payment("p", "s", early, D("120.25")), []), 1)
    rollover = Posting("s", due, 1, allocator.apply_credit("s", due, [item]))
    journal = [rollover, payment]
    before = Reports(early, [item], journal).student_ledger("s")
    assert before.advance_credit == D("120.25") and not before.balances.rows
    after = Reports(due, [item], journal).student_ledger("s")
    assert after.outstanding == 0 and after.advance_credit == D("20.25")
    assert "credit application" in after.console()


def test_overdue_threshold_and_deterministic_student_order():
    items = [Demand(s, "a", due, D("100")) for s in ("Z", "A")]
    assert not Reports(due + timedelta(days=60), items, []).defaulters().rows
    report = Reports(due + timedelta(days=61), items, [])
    assert report.defaulters().rows == (("A", "DEFAULTER", "WITHHELD", 1600),
                                        ("Z", "DEFAULTER", "WITHHELD", 1600))
    assert [row[0] for row in report.fee_demand().rows] == ["A", "Z"]
