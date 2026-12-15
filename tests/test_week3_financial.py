from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from src.cheque_bounce import ChequeBounce
from src.integration import Demand, financial_reports
from src.payments import Payment
from src.withdrawals import TermTuition, Withdrawal, settle_withdrawal

DUE = date(2026, 8, 10)
DAY = timedelta(days=1)
TUITION = Demand("A", "i", DUE, "tuition", "tuition", D("15000"))
CHEQUE = Payment("c", "A", DUE, D("15000"), "CHEQUE")
BOUNCE = ChequeBounce("b", "c", DUE + 15 * DAY)
TERMS = (TermTuition(DUE, D("30000"), D("20000")),
         TermTuition(DUE + 120 * DAY, D("30000"), D("30000")))
WITHDRAW = Withdrawal("A", DUE - 30 * DAY, DUE - DAY, TERMS, D("9000"), D("1000"))


def ledger(day, payments=(CHEQUE,), events=(BOUNCE,), lines=(TUITION,)):
    return financial_reports(lines, payments, day, bounces=events).student_ledger("A")


def test_br10_historical_cutoff_and_original_effective_date():
    assert ledger(BOUNCE.notified_on - DAY).outstanding == 0
    after = ledger(BOUNCE.notified_on)
    assert after.outstanding == 16250
    assert (DUE, "reversal", "b", "", "c", -15000, "") in after.transactions.rows
    assert any(row[2:] == ("late_fee", 750, 0, 750) for row in after.balances.rows)
    assert ledger(DUE + 31 * DAY).outstanding == 17000


def test_br10_replays_later_payment_and_clears_bounce_charge():
    cash = Payment("p", "A", DUE + DAY, D("5050"))
    after = ledger(BOUNCE.notified_on, (CHEQUE, cash))
    assert after.outstanding == 11200
    final = Payment("final", "A", BOUNCE.notified_on, D("11200"))
    assert ledger(BOUNCE.notified_on, (CHEQUE, cash, final)).outstanding == 0


def test_br10_reverses_advance_consumed_across_installments():
    future = replace(TUITION, installment_id="ii", due_date=DUE + DAY)
    p = replace(CHEQUE, payment_date=DUE - DAY, amount=D("20000"))
    lines = (TUITION, future)
    assert ledger(DUE + DAY, (p,), lines=lines).outstanding == 10000
    after = ledger(BOUNCE.notified_on, (p,), lines=lines)
    assert after.advance_credit == 0
    assert after.outstanding == 30000 + 750 + 700 + 500


@pytest.mark.parametrize("payments,events", [
    ((), (BOUNCE,)), ((CHEQUE,), (BOUNCE, BOUNCE)),
    ((CHEQUE,), (BOUNCE, replace(BOUNCE, event_id="b2"))),
    ((CHEQUE,), (replace(BOUNCE, notified_on=DUE-DAY),)),
    ((replace(CHEQUE, method="CASH"),), (BOUNCE,)),
    ((CHEQUE, CHEQUE), (BOUNCE,)), ((CHEQUE,), (replace(BOUNCE, event_id="c"),)),
    ((replace(CHEQUE, amount=D("-1")),), (BOUNCE,)),
    ((replace(CHEQUE, payment_date="2026-08-10"),), ()),
])
def test_invalid_events_leave_original_history_replayable(payments, events):
    with pytest.raises(ValueError):
        ledger(BOUNCE.notified_on, payments, events)
    assert ledger(DUE).outstanding == 0


@pytest.mark.parametrize("days,refund,cancelled", [(29, 30000, 0), (30, 50000, 10000), (31, 50000, 10000)])
def test_br09_notice_per_unstarted_term(days, refund, cancelled):
    result = settle_withdrawal(replace(WITHDRAW, notice=DUE-days*DAY), D("0"))
    assert (result.tuition_refund, result.cancelled_unpaid_tuition) == (refund, cancelled)
    assert result.releasable_deposit == 8000 and result.tc_status == "ISSUED"


def test_withdrawal_effective_date_and_nonrefundable_heads():
    request = replace(WITHDRAW, terms=(replace(TERMS[0], charged=D("15000"), paid=D("0")),))
    lines = (replace(TUITION, term_start=DUE),
             replace(TUITION, group="other", head="development", outstanding=D("100")))
    assert financial_reports(lines, [], request.effective-DAY, withdrawals=[request]).student_ledger("A").clearance is None
    report = financial_reports(lines, [], DUE, withdrawals=[request])
    result = report.student_ledger("A").clearance
    assert result.cancelled_unpaid_tuition == 15000 and result.tuition_refund == 0
    assert report.fee_demand().rows == (("A", "i", DUE, 100),)
    assert result.tc_status == "BLOCKED" and result.releasable_deposit == 0


def test_last_term_and_excess_damages_clearance():
    request = replace(WITHDRAW, effective=TERMS[-1].start, verified_damages=D("9500"))
    day = request.effective
    open_account = financial_reports([], [], day, withdrawals=[request]).student_ledger("A")
    assert open_account.clearance.tuition_refund == 0 and open_account.outstanding == 500
    closed = financial_reports([], [Payment("pay", "A", day, D("500"))], day, withdrawals=[request])
    assert closed.student_ledger("A").clearance.tc_status == "ISSUED"


@pytest.mark.parametrize("requests", [[WITHDRAW, WITHDRAW], [replace(WITHDRAW, notice=DUE)],
                                      [replace(WITHDRAW, deposit_held=D("NaN"))],
                                      [replace(WITHDRAW, terms=(replace(TERMS[0], paid=D("31000")),))]])
def test_invalid_withdrawals(requests):
    with pytest.raises(ValueError):
        financial_reports([], [], DUE, withdrawals=requests)


def test_itemized_heads_as_of_date_and_student_isolation():
    lines = [replace(TUITION, group=g, head=h, outstanding=D("100"))
             for g, h in (("other", "lab"), ("other", "exam"), ("addon", "transport"), ("addon", "hostel"))]
    lines.append(replace(TUITION, student_id="B"))
    report = financial_reports(lines, [Payment("p", "A", DUE, D("400"))], DUE+61*DAY)
    assert {row[2] for row in report.student_ledger("A").balances.rows} >= {"exam", "lab", "transport", "hostel"}
    assert report.fee_demand().rows == (("B", "i", DUE, 16500),)
    assert report.defaulters().rows == (("B", "DEFAULTER", "WITHHELD", 16500),)

def test_advance_billing_keeps_refund_and_cancelled_debt_separate():
    early = DUE - 40 * DAY
    item = replace(TUITION, due_date=early, term_start=DUE)
    p = replace(CHEQUE, amount=D("1000"), payment_date=early)
    request = replace(WITHDRAW, terms=(TermTuition(DUE, D("15000"), D("1000")),))
    result = financial_reports([item], [p], DUE, withdrawals=[request]).student_ledger("A")
    assert result.clearance.tuition_refund == 1000
    assert result.clearance.cancelled_unpaid_tuition == 14000
    assert result.outstanding == 1500  # capped arrears before the cancellation
    assert result.balances.rows[0][3:] == (1000, 1000, 0)
    assert any(row[1] == "tuition cancellation" and row[5] == 14000 for row in result.transactions.rows)


def test_schedule_detail_must_reconcile():
    from src.integration import integrated_reports
    from src.models import Installment

    item = Installment("i", "A", DUE, D("15000"), D("100"), D("200"))
    lines = [TUITION, replace(TUITION, group="other", head="lab", outstanding=D("100")),
             replace(TUITION, group="addon", head="transport", outstanding=D("200"))]
    result = integrated_reports([item], [], DUE, itemized={("A", "i"): lines})
    assert result.student_ledger("A").outstanding == 15300
    with pytest.raises(ValueError, match="disagree"):
        integrated_reports([item], [], DUE, itemized={("A", "i"): lines[:-1]})

def test_bounce_restates_withdrawal_refund_from_mapped_receipts():
    first_day = DUE - 40 * DAY
    item = replace(TUITION, due_date=first_day, term_start=DUE)
    original = replace(CHEQUE, payment_date=first_day)
    request = replace(WITHDRAW, terms=(TermTuition(DUE, D("15000"), D("15000")),))
    def statement(cutoff):
        return financial_reports([item], [original], cutoff, bounces=[BOUNCE],
                                 withdrawals=[request]).student_ledger("A")
    assert statement(request.effective).clearance.tuition_refund == 15000
    corrected = statement(BOUNCE.notified_on)
    assert corrected.clearance.tuition_refund == 0
    assert corrected.outstanding == 2000
