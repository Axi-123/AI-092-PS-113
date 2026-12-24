from datetime import date, timedelta
from decimal import Decimal as D
from pathlib import Path

import pytest

from src.addons import RemovalProrationPolicy, book_transport, calculate_addon_schedule_charges
from src.fees import load_fee_cards_csv
from src.integration import enrolled_schedule, integrated_reports
from src.payments import Payment
from src.students import Category, Student, StudentRegistry

APRIL = date(2026, 4, 10)
CARDS = load_fee_cards_csv(Path(__file__).resolve().parents[1] / "data/fee_cards.csv")


def family(category):
    registry = StudentRegistry()
    for index in range(3):
        registry.add(Student(str(index), "Child", "6", "A", date(2020 + index, 4, 1),
                             "family", frozenset([category])))
    return registry


def test_capped_concession_annual_discount_transport_and_late_payment():
    booking = book_transport("2", "B", date(2026, 4, 1), end_date=APRIL, removal_policy=RemovalProrationPolicy.FULL_MONTH_ON_ACTIVE)
    charges = calculate_addon_schedule_charges(academic_year=2026, transport_booking=booking)
    fee, schedule = enrolled_schedule(family(Category.STAFF_WARD), "2", CARDS, "ANNUAL",
                                      APRIL, 2026, charges)
    assert (fee.combined_rate, fee.net_tuition, fee.plan_discount) == (D(".60"), 24000, 720)
    assert fee.annual_total == 43280
    assert schedule[0].add_ons_due == 2400
    day = APRIL + timedelta(days=8)
    payment = Payment("p", "2", day, D("44000"))
    report = integrated_reports(schedule, [payment], day)
    ledger = report.student_ledger("2")
    assert [(row[4], row[5]) for row in ledger.transactions.rows if row[1] == "allocation"] == [
        ("late_fee", 50), ("tuition", 23280), ("other", 20000), ("addon", 670)]
    assert ledger.outstanding == D("1730")
    assert integrated_reports(schedule, [payment], APRIL).student_ledger("2").outstanding == 45680


def test_ews_and_advance_credit_at_next_maturity():
    fee, schedule = enrolled_schedule(family(Category.EWS), "2", CARDS, "TERM", APRIL, 2026)
    assert fee.net_tuition == 0 and fee.non_tuition_total == 10000
    p = Payment("advance", "2", APRIL, D("5000.25"))
    first = integrated_reports(schedule, [p], APRIL).student_ledger("2")
    assert first.advance_credit == D("1000.25") and first.outstanding == 0
    second = integrated_reports(schedule, [p], schedule[1].due_date).student_ledger("2")
    assert second.outstanding == D("1999.75") and second.advance_credit == 0
    for days, withheld in [(60, False), (61, True)]:
        report = integrated_reports(schedule, [p], schedule[1].due_date + timedelta(days=days))
        assert bool(report.defaulters().rows) == withheld


def test_inactive_enrollment_rejected():
    with pytest.raises(ValueError, match="not enrolled"):
        enrolled_schedule(family(Category.MERIT), "2", CARDS, "TERM", date(2019, 1, 1), 2026)
