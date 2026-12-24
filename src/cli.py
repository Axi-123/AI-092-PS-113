"""Run one dated fee statement from CSV masters and a JSON event file."""
import argparse
import json
from collections import defaultdict
from dataclasses import replace
from datetime import date
from decimal import Decimal, DecimalException
from pathlib import Path

from .addons import AddOnEvent, load_transport_rates_csv
from .cheque_bounce import ChequeBounce
from .concessions import concession_result
from .demand_bundle import build_student_demand_bundle
from .fee_revisions import FeeRevisionEvent, apply_fee_revision
from .fees import ADMISSION_FEE, load_fee_cards_csv
from .integration import Demand, financial_reports
from .models import Student, ZERO, round_currency, to_decimal
from .payments import Payment
from .reports import Table
from .validation import load_students_csv, parse_iso_date
from .withdrawals import TermTuition, Withdrawal


def _amount(value):
    if isinstance(value, str) and "," in value:
        raise ValueError("Use ungrouped amounts")
    amount = to_decimal(value)
    if amount < ZERO or amount != round_currency(amount):
        raise ValueError("Expected nonnegative INR with at most two decimal places")
    return amount


def _split_heads(total, weights):
    """Split an installment by source weights. Keep its exact paise total."""
    remaining = total
    denominator = sum(weights.values(), ZERO)
    for head, weight in weights.items():
        if weight:
            share = round_currency(remaining * weight / denominator)
            yield head, share
            remaining -= share
            denominator -= weight
    if remaining:
        raise ValueError("Missing fee head weights")


def _events(config, registry, cutoff):
    ids = set()
    events = []
    for raw in config["events"]:
        event = dict(raw)
        day = parse_iso_date(event.pop("date"))
        if day > cutoff:
            continue
        key = event.pop("id")
        if not isinstance(key, str) or not key.strip() or key in ids:
            raise ValueError(f"Invalid or duplicate event ID {key!r}")
        ids.add(key)
        kind = event.pop("type")
        sid = event.pop("student", None)
        if kind not in ("revision", "bounce"):
            student = registry.get(sid)
            if day < student.admission_date:
                raise ValueError(f"{key} precedes admission")
        elif sid is not None:
            raise ValueError(f"{kind} does not take a student field")
        events.append((day, kind, key, sid, event))
    return sorted(events, key=lambda row: row[0])


def _student_lines(student, registry, cards, rates, plan, year, cutoff, addons, revisions, withdrawal):
    """Only dated changes known at cutoff can affect this student's schedule."""
    sid = student.student_id
    start = max(date(year, 4, 1), student.admission_date)
    model = Student(sid, student.name, student.grade, student.section, student.admission_date)
    midyear = student.admission_date > date(year, 4, 1)
    options = dict(academic_year=year, as_of_date=cutoff, is_mid_year=midyear,
                   transport_rate_card=rates, addon_events=addons)
    # Admission is a one-time charge, kept outside the recurring plan and revisions.
    options["include_admission_fee"] = False
    initial = concession_result(registry, sid, start)
    bundle = build_student_demand_bundle(model, cards, initial, plan, **options)
    schedule = []
    priced = {initial: bundle.installments}
    for i, item in enumerate(bundle.installments):
        day = max(item.due_date, start)
        rank_date = min(day, cutoff, student.withdrawal_date or cutoff)
        profile = concession_result(registry, sid, rank_date)
        if profile not in priced:
            priced[profile] = build_student_demand_bundle(model, cards, profile, plan, **options).installments
        schedule.append(replace(priced[profile][i], due_date=day))
    for revision in revisions:
        if student.withdrawal_date and revision.effective_date >= student.withdrawal_date:
            continue
        schedule = apply_fee_revision(schedule, revision).updated_schedule

    charges = defaultdict(lambda: defaultdict(Decimal))
    for row in bundle.addon_audit:
        charges[row["allocated_installment_id"]][row["addon_type"].lower()] += Decimal(row["amount"])
    heads = bundle.calculated_fee.head_breakdown
    weights = {name: heads[name] for name in ("development", "lab", "activity", "exam", "admission_fee")}
    lines = []
    if student.admission_date >= date(year, 4, 1):
        lines.append(Demand(sid, f"{sid}-admission", start, "other", "admission_fee", ADMISSION_FEE))
    terms = defaultdict(Decimal)
    calendar = withdrawal["starts"] if withdrawal else []
    for item in schedule:
        due = item.due_date
        iid = item.installment_id
        if withdrawal and plan == "ANNUAL":
            shares = withdrawal["annual_shares"]
            if len(shares) != len(calendar) or sum(shares, ZERO) != item.tuition_due:
                raise ValueError("Annual term tuition shares must reconcile to discounted tuition")
            for term, share in zip(calendar, shares):
                terms[term] += share
                lines.append(Demand(sid, iid, due, "tuition", f"tuition/{term}", share, term))
        else:
            term = None
            if withdrawal:
                term = max((t for t in calendar if t <= due), default=None)
                if term is None:
                    raise ValueError("No term calendar entry for scheduled tuition")
                terms[term] += item.tuition_due
            lines.append(Demand(sid, iid, due, "tuition", "tuition", item.tuition_due, term))
        for head, amount in _split_heads(item.other_heads_due, weights):
            lines.append(Demand(sid, iid, due, "other", head, amount))
        for head, amount in charges[iid].items():
            lines.append(Demand(sid, iid, due, "addon", head, amount))
    for account in bundle.hostel_settlements:
        if not withdrawal or account.withdrawal_date != student.withdrawal_date:
            if account.excess_damages_due:
                lines.append(Demand(sid, f"{sid}-recovery", account.withdrawal_date,
                                    "other", "hostel_recovery", account.excess_damages_due))
    if bundle.hostel_security_deposit_due_now:
        activated = next(e.effective_date for e in addons if e.addon_type == "HOSTEL")
        lines.append(Demand(sid, f"{sid}-deposit", activated, "addon", "hostel_deposit",
                            bundle.hostel_security_deposit_due_now))
    if withdrawal:
        # Show scheduled tuition net of future cancellations, retaining the issued
        # amounts in the settlement audit for reconciliation.
        cancelled = {d.installment_id for d in lines if d.term_start and d.due_date > student.withdrawal_date
                     and d.term_start > student.withdrawal_date
                     and (d.term_start - withdrawal["notice"]).days >= 30}
        schedule = [replace(item, tuition_due=ZERO) if item.installment_id in cancelled else item
                    for item in schedule]
    return schedule, lines, tuple(TermTuition(t, terms[t], ZERO) for t in calendar), bundle.hostel_settlements


def run_file(path, cutoff):
    path = Path(path)
    config = json.loads(path.read_text(encoding="utf-8-sig"), parse_float=Decimal)
    year = config["academic_year"]
    cards = load_fee_cards_csv(path.parent / config["fees"])
    rates = load_transport_rates_csv(path.parent / config["transport"])
    registry = load_students_csv(path.parent / config["students"], cards)
    plans = config["plans"]
    for sid in plans:
        registry.get(sid)
        if not isinstance(plans[sid], str):
            raise ValueError(f"Invalid plan for {sid}")
    payments, bounces, addons, revisions = [], [], defaultdict(list), []
    exits = {}
    deferred = []
    for day, kind, key, sid, fields in _events(config, registry, cutoff):
        if kind == "payment":
            payments.append(Payment(key, sid, day, _amount(fields.pop("amount")), fields.pop("method")))
        elif kind == "bounce":
            bounces.append(ChequeBounce(key, fields.pop("payment"), day))
        elif kind == "revision":
            revision = FeeRevisionEvent(key, day, to_decimal(fields.pop("rate")),
                                        fields.pop("board_approved", False), fields.pop("target"), year)
            outcome = apply_fee_revision([], revision)
            if outcome.applied_scope == "NEXT_ACADEMIC_YEAR":
                deferred.append((key, day, revision.revision_rate, outcome.scheduled_academic_year))
            else:
                revisions.append(revision)
        elif kind == "addon":
            if sid in exits:
                raise ValueError("Service event after withdrawal")
            if not isinstance(fields.get("service"), str):
                raise ValueError("An add-on requires a service name")
            addons[sid].append(AddOnEvent(key, sid, fields.pop("service"), fields.pop("action"),
                                          day, fields.pop("zone", None), fields.pop("room", None),
                                          damages=_amount(fields.pop("damages", "0"))))
        elif kind == "withdraw":
            if sid in exits:
                raise ValueError("Duplicate withdrawal")
            starts = [parse_iso_date(t) for t in fields.pop("terms")]
            if not starts or starts != sorted(set(starts)):
                raise ValueError("Supply ordered unique term starts")
            registry.withdraw(sid, day)
            exits[sid] = dict(starts=starts, notice=parse_iso_date(fields.pop("notice")),
                              damages=_amount(fields.pop("damages", "0")),
                              annual_shares=[_amount(x) for x in fields.pop("annual_shares", [])])
            for service in ("TRANSPORT", "HOSTEL"):
                history = [e for e in addons[sid] if e.addon_type == service]
                if history and history[-1].event_type.value != "REMOVE":
                    addons[sid].append(AddOnEvent(f"{key}/{service}", sid, service, "REMOVE", day))
        else:
            raise ValueError(f"Unknown event type {kind}")
        if fields:
            raise ValueError(f"Unexpected fields in {key}: {sorted(fields)}")

    schedule, demands, withdrawals = [], [], []
    hostel_exits = {}
    for student in registry.students():
        sid = student.student_id
        if student.admission_date > cutoff or cutoff < date(year, 4, 1):
            continue
        if student.withdrawal_date and student.withdrawal_date <= cutoff and sid not in exits:
            raise ValueError(f"Missing withdrawal details for {sid}")
        plan = plans[sid].upper()
        request = exits.get(sid)
        items, lines, terms, settlements = _student_lines(
            student, registry, cards, rates, plan, year, cutoff, addons[sid], revisions, request
        )
        schedule.extend(items)
        demands.extend(lines)
        for settlement in settlements:
            if settlement.withdrawal_date != student.withdrawal_date:
                hostel_exits[sid] = settlement
        if request:
            held = sum((line.outstanding for line in lines if line.head == "hostel_deposit"), ZERO)
            if sid in hostel_exits:
                held = ZERO
            withdrawals.append(Withdrawal(sid, request["notice"], student.withdrawal_date, terms,
                                          held, request["damages"]))
    reports = financial_reports(demands, payments, cutoff, bounces=bounces, withdrawals=withdrawals, hostel_exits=hostel_exits)
    reports.deferred_revisions = Table(("revision", "requested", "rate", "academic_year"), tuple(deferred))
    return schedule, reports


def main():
    parser = argparse.ArgumentParser(description="PS-113 dated school fee reports")
    parser.add_argument("file", type=Path)
    parser.add_argument("--as-of", required=True, type=parse_iso_date)
    parser.add_argument("--report", choices=("ledger", "schedule", "demand", "defaulters"), required=True)
    parser.add_argument("--student")
    args = parser.parse_args()
    try:
        schedule, reports = run_file(args.file, args.as_of)
        if args.student and not any(i.student_id == args.student for i in schedule):
            parser.error("Unknown student at assessment date")
        if args.report == "ledger":
            if not args.student:
                parser.error("ledger requires an enrolled --student at this date")
            print(reports.student_ledger(args.student).console())
        elif args.report == "schedule":
            if reports.deferred_revisions.rows:
                print(reports.deferred_revisions.console())
            rows = tuple((i.student_id, i.installment_id, i.due_date, i.tuition_due,
                          i.other_heads_due, i.add_ons_due, i.total_due)
                         for i in schedule if not args.student or i.student_id == args.student)
            print(Table(("student", "installment", "due", "tuition", "other", "services", "total"), rows).console())
        else:
            table = reports.fee_demand() if args.report == "demand" else reports.defaulters()
            if args.student:
                table = Table(table.columns, tuple(r for r in table.rows if r[0] == args.student))
            print(table.console())
    except (ValueError, KeyError, TypeError, OSError, DecimalException) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
