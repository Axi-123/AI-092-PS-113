"""Deterministic CLI fixture demonstrating ANNUAL, TERM, and MONTHLY outputs."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from src.addons import (
    AddOnAllocationPolicy,
    attach_addons_to_schedule,
    book_hostel,
    book_transport,
    calculate_addon_schedule_charges,
    load_transport_rates_csv,
)
from src.fees import annual_fee_breakdown, load_fee_cards_csv
from src.installments import generate_installment_schedule, serialize_schedule_for_payments
from src.models import ConcessionResult, HostelRoomType, PlanType, Student

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    fee_cards = load_fee_cards_csv(ROOT / "data" / "fee_cards.csv")
    transport_rates = load_transport_rates_csv(ROOT / "data" / "transport_rates.csv")

    student = Student(
        student_id="STU-2026-001",
        name="Rohan Nair",
        grade="6",
        section="A",
        admission_date="2026-04-01",
        category="MERIT",
    )
    concession = ConcessionResult(
        student_id=student.student_id,
        category_rate=Decimal("0.10"),
        sibling_rate=Decimal("0.05"),
        combined_rate=Decimal("0.15"),
    )

    transport = book_transport(
        student.student_id,
        "B",
        start_date="2026-04-16",  # after 15th -> half-month for April
        rate_card=transport_rates,
    )
    hostel = book_hostel(
        student.student_id,
        HostelRoomType.SHARED,
        start_date="2026-04-10",
        concession=concession,  # ignored per BR-05
    )
    addon_charges = calculate_addon_schedule_charges(
        academic_year=2026,
        transport_booking=transport,
        hostel_account=hostel,
    )

    print(f"Student: {student.name} ({student.student_id}), Grade {student.grade}")
    print(f"Hostel Security Deposit (separate one-time): INR {hostel.security_deposit_due_now}")

    for plan in (PlanType.ANNUAL, PlanType.TERM, PlanType.MONTHLY):
        calc = annual_fee_breakdown(student, fee_cards, concession, plan=plan)
        base_schedule = generate_installment_schedule(calc, academic_year=2026)
        full_schedule = attach_addons_to_schedule(
            base_schedule,
            addon_charges,
            policy=AddOnAllocationPolicy.PERIOD_MATCH,
        )
        exported = serialize_schedule_for_payments(full_schedule, as_of_date="2026-04-05")

        print(f"\n=== PLAN: {plan.value} ===")
        print(
            f"Net Tuition (post-concession): INR {calc.net_tuition} | "
            f"Plan Discount: INR {calc.plan_discount} | "
            f"Non-Tuition: INR {calc.non_tuition_total} | "
            f"Annual Fee Total: INR {calc.annual_total}"
        )
        for row in exported:
            print(
                f"  {row['installment_id']} | Due {row['due_date']} | "
                f"Tuition {row['tuition_due']} | Other {row['other_heads_due']} | "
                f"Add-ons {row['add_ons_due']} | Total {row['total_due']} | {row['status']}"
            )


if __name__ == "__main__":
    main()
