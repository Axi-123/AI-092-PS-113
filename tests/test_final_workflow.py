"""Synthetic acceptance checks through the same file interface used in the demo."""
from datetime import date
from decimal import Decimal as D
import json
from pathlib import Path

import pytest

from src.cli import run_file
from src.fees import calculate_annual_fee
from src.installments import generate_installment_schedule
from src.models import FeeStructure

DEMO = Path(__file__).resolve().parents[1] / "data" / "synthetic_demo.json"
AUG = date(2026, 8, 10)


def fixture(tmp_path, events):
    config = json.loads(DEMO.read_text(encoding="utf-8-sig"))
    for key in ("fees", "transport", "students"):
        config[key] = str(DEMO.parent / config[key])
    config["events"] = events
    path = tmp_path / "commands.json"
    path.write_text(json.dumps(config))
    return path


def test_br01_e08_whole_rupee_example():
    fee = calculate_annual_fee("s", FeeStructure("6", 100003, 0, 0, 0, 0), plan="MONTHLY")
    items = generate_installment_schedule(fee, academic_year=2026)
    assert [item.total_due for item in items] == [10000] * 9 + [10003]
    assert items[-1].due_date == date(2027, 1, 10)


def test_br02_br04_e02_e04_rerank_and_price():
    before, _ = run_file(DEMO, date(2026, 7, 30))
    after, _ = run_file(DEMO, AUG)
    initial = [i for i in before if i.student_id == "D002"]
    current = [i for i in after if i.student_id == "D002"]
    assert initial[0] == current[0]
    assert initial[0].add_ons_due == D("9600")
    assert [i.tuition_due for i in initial] == [21600, 16200, 16200]
    assert [i.tuition_due for i in current] == [21600, 18000, 18000]


def test_br03_br06_br12_e01_e03_cap_and_payment_on_grace_day():
    items, report = run_file(DEMO, date(2026, 4, 17))
    assert sum(i.tuition_due for i in items if i.student_id == "D003") == 22400
    ledger = report.student_ledger("D003")
    assert ledger.outstanding == ledger.advance_credit == 0
    assert ledger.balances.rows[-1][2:4] == ("late_fee", 0)
    assert sum(i.total_due for i in items if i.student_id == "D006") == 8000


def test_br06_br10_e05_cap_and_cutoff():
    _, before = run_file(DEMO, date(2026, 5, 24))
    _, after = run_file(DEMO, date(2026, 5, 25))
    assert before.student_ledger("D006").advance_credit == 1000
    ledger = after.student_ledger("D006")
    assert ledger.outstanding == 10000 and ledger.advance_credit == 0
    charges = {row[2]: row[3] for row in ledger.balances.rows}
    assert charges["cheque_bounce_charge"] == 500 and charges["late_fee"] == 1500


def test_br05_br09_e07_deposit_and_30_day_notice():
    _, report = run_file(DEMO, AUG)
    ledger = report.student_ledger("D001")
    assert ledger.clearance.tc_status == "ISSUED"
    assert ledger.clearance.tuition_refund == 41904
    assert ledger.clearance.releasable_deposit == 8000
    assert sum(r[3] for r in ledger.balances.rows if r[2] == "hostel_deposit") == 9000


def test_br08_e06_august_16_cli(tmp_path):
    path = fixture(tmp_path, [])
    config = json.loads(path.read_text())
    rows = Path(config["students"]).read_text().splitlines()
    student = tmp_path / "students.csv"
    student.write_text(rows[0] + "\nM,Mid Year,6,A,2026-08-16,,,,ACTIVE,,\n")
    config.update(students="students.csv", plans={"M": "ANNUAL"})
    path.write_text(json.dumps(config))
    items, reports = run_file(path, date(2026, 9, 10))
    assert items[0].tuition_due == D("29100")
    assert items[0].other_heads_due == 15000
    assert sum(r[3] for r in reports.student_ledger("M").balances.rows if r[2] == "admission_fee") == 10000
    assert reports.student_ledger("M").outstanding == 54100


def test_br11_effective_revision():
    items, _ = run_file(DEMO, date(2026, 8, 15))
    assert [i.tuition_due for i in items if i.student_id == "D002"] == [21600, 18000, 19440]


@pytest.mark.parametrize("day", ["2026-04-01", "2026-04-17", "2026-07-31", "2026-12-31"])
def test_br07_reconcile_and_repeat(day):
    cutoff = date.fromisoformat(day)
    items, reports = run_file(DEMO, cutoff)
    _, again = run_file(DEMO, cutoff)
    assert reports.fee_demand() == again.fee_demand()
    assert reports.defaulters() == again.defaulters()
    for sid in {i.student_id for i in items}:
        ledger = reports.student_ledger(sid)
        assert ledger == again.student_ledger(sid)
        assert all(row[0] <= cutoff for row in ledger.transactions.rows)
        assert all(row[3] - row[4] == row[5] >= 0 for row in ledger.balances.rows)
        assert ledger.outstanding == sum(row[-1] for row in reports.fee_demand().rows if row[0] == sid)
        received = sum(row[5] for row in ledger.transactions.rows if row[1] == "payment")
        assert received == sum(row[4] for row in ledger.balances.rows) + ledger.advance_credit


@pytest.mark.parametrize("change", [
    {"student": "missing"}, {"date": "2026-02-30"}, {"amount": "NaN"},
    {"amount": "-1"}, {"amount": "0.001"}, {"method": "INVALID"}, {},
])
def test_bad_or_duplicate_command(tmp_path, change):
    payment = dict(type="payment", date="2026-04-10", id="X", student="D001", amount="10", method="CASH")
    events = [dict(payment, **change)] if change else [payment, payment]
    with pytest.raises((ValueError, KeyError)):
        run_file(fixture(tmp_path, events), AUG)



def test_br11_approved_deferral_and_invalid_flag(tmp_path):
    event = dict(id="R", type="revision", date="2026-05-01", rate="0.12",
                 board_approved=True, target="TUITION_ONLY")
    schedule, reports = run_file(fixture(tmp_path, [event]), AUG)
    assert reports.deferred_revisions.rows == (("R", date(2026, 5, 1), D("0.12"), 2027),)
    assert schedule == run_file(fixture(tmp_path, []), AUG)[0]
    with pytest.raises(ValueError):
        run_file(fixture(tmp_path, [dict(event, board_approved="false")]), AUG)


def test_br05_hostel_exit_after_security_deposit_payment(tmp_path):
    events = [
        dict(id="H", type="addon", service="HOSTEL", action="ACTIVATE", room="SHARED",
             student="D002", date="2026-04-01"),
        dict(id="P", type="payment", student="D002", amount="9000", method="CASH", date="2026-04-01"),
        dict(id="X", type="addon", service="HOSTEL", action="REMOVE", damages="500",
             student="D002", date="2026-05-31"),
    ]
    _, reports = run_file(fixture(tmp_path, events), AUG)
    assert any(row[1] == "hostel refund due" and row[5] == 8500
               for row in reports.student_ledger("D002").transactions.rows)
