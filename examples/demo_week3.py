"""Deterministic Week 3 CLI demonstration: revisions, add-on events, rerank, and term refunds."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

from src.addons import AddOnEvent, AddOnEventType
from src.fee_revisions import (
    FeeRevisionEvent,
    apply_sibling_rerank_adjustment,
    calculate_refundable_term_tuition,
)
from src.fees import load_fee_cards_csv
from src.integration import build_student_demand_bundle
from src.models import ConcessionResult, InstallmentStatus, PlanType, Student

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    fee_cards = load_fee_cards_csv(ROOT / "data" / "fee_cards.csv")
    student = Student("STU-W3-01", "Meera Krishnan", "6", "B", "2026-04-01")
    concession = ConcessionResult("STU-W3-01", sibling_rate=Decimal("0.10"))

    addon_events = [
        AddOnEvent("EV-1", "STU-W3-01", "TRANSPORT", AddOnEventType.ACTIVATE, date(2026, 4, 15), zone="A"),
        AddOnEvent("EV-2", "STU-W3-01", "TRANSPORT", AddOnEventType.CHANGE_ROUTE, date(2026, 8, 10), zone="C"),
    ]
    revision_events = [
        FeeRevisionEvent("REV-5PCT", date(2026, 8, 10), Decimal("0.05")),
    ]

    bundle = build_student_demand_bundle(
        student,
        fee_cards,
        concession,
        PlanType.TERM,
        addon_events=addon_events,
        revision_events=revision_events,
        as_of_date="2026-08-15",
    )
    print(f"=== Week 3 Integration Bundle: {bundle.student_id} ===")
    for row in bundle.serialized_schedule:
        print(
            f"  {row['installment_id']} | Due {row['due_date']} | "
            f"Tuition {row['tuition_due']} | Other {row['other_heads_due']} | "
            f"Add-ons {row['add_ons_due']} | Total {row['total_due']} | {row['status']}"
        )

    # Simulate Term 1 paid, then sibling rerank effective 2026-09-01 (E04)
    paid_sched = [
        replace(
            bundle.installments[0],
            paid_amount=bundle.installments[0].total_due,
            status=InstallmentStatus.PAID,
        ),
        bundle.installments[1],
        bundle.installments[2],
    ]
    rerank = apply_sibling_rerank_adjustment(
        paid_sched,
        student,
        fee_cards,
        ConcessionResult("STU-W3-01", sibling_rate=Decimal("0.00")),
        effective_date="2026-09-01",
        plan=PlanType.TERM,
    )
    print(f"\n=== E04 Sibling Rerank Delta (future only): INR {rerank.total_tuition_delta} ===")

    # 30-day withdrawal notice before Term 3 vs Term 2 (E07)
    est = calculate_refundable_term_tuition(
        [
            replace(bundle.installments[0], paid_amount=bundle.installments[0].total_due, status=InstallmentStatus.PAID),
            replace(bundle.installments[1], paid_amount=bundle.installments[1].total_due, status=InstallmentStatus.PAID),
            bundle.installments[2],
        ],
        notice_date="2026-07-11",
    )
    print(
        f"=== E07 Refundable Term Tuition (notice 2026-07-11): "
        f"INR {est.paid_tuition_refundable} (eligible={est.eligible_installment_ids}) ==="
    )


if __name__ == "__main__":
    main()
