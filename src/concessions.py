"""Category and sibling concessions (BR-02, BR-03, BR-12 steps 1-3).

All percentages are whole-number percentages held as Decimal (10 means 10%).
Amounts are not rounded here.
"""

from dataclasses import dataclass, field
from decimal import Decimal

from src.models import ConcessionResult
from src.students import Category

ZERO = Decimal("0")
HUNDRED = Decimal("100")

CATEGORY_TUITION_PCT = {
    Category.STAFF_WARD: Decimal("50"),
    Category.MERIT: Decimal("25"),
    Category.EWS: Decimal("100"),
}
EWS_OTHER_HEADS_PCT = Decimal("50")
MERIT_THRESHOLD = Decimal("90")
COMBINED_CAP_PCT = Decimal("60")


@dataclass(frozen=True)
class StudentConcessionProfile:
    student_id: str
    applied_category: Category | None
    sibling_rank: int
    category_pct: Decimal
    sibling_pct: Decimal
    tuition_discount_pct: Decimal
    other_heads_discount_pct: Decimal
    cap_pct: Decimal = COMBINED_CAP_PCT
    cap_applied: bool = False  # True when category + sibling exceeded the cap
    ews_standalone: bool = False


@dataclass(frozen=True)
class CalculatedFee:
    """Concession breakdown. Plan discount and add-ons are applied downstream."""

    student_id: str
    tuition_before_discount: Decimal
    category_pct: Decimal
    sibling_pct: Decimal
    combined_pct: Decimal
    tuition_concession: Decimal
    net_tuition: Decimal
    other_heads_before_discount: Decimal
    other_heads_concession: Decimal
    non_tuition_total: Decimal
    cap_pct: Decimal = COMBINED_CAP_PCT
    cap_applied: bool = False
    head_reductions: dict = field(default_factory=dict)  # per non-tuition head


def eligible_categories(student):
    """Categories the student qualifies for. Merit depends only on the score."""
    eligible = set(student.categories) - {Category.MERIT}
    score = student.prior_year_percentage
    if score is not None and score >= MERIT_THRESHOLD:
        eligible.add(Category.MERIT)
    return eligible


def highest_category(student):
    return max(eligible_categories(student), key=CATEGORY_TUITION_PCT.get, default=None)


def sibling_pct_for_rank(rank):
    if rank < 1:
        raise ValueError("sibling rank starts at 1")
    if rank == 1:
        return ZERO
    if rank == 2:
        return Decimal("10")
    return Decimal("20")


def _combine(category, category_pct, sibling_pct):
    """BR-12 steps 2-3: stack sibling on category, then apply the cap.

    CLARIFICATION PENDING (mentor): BR-03 lets sibling stack but also gives EWS
    a standalone 100% tuition waiver. Provisional rule, isolated here: EWS is
    100% tuition + 50% other heads, outside the 60% cap, so a sibling rate adds
    nothing. Change only this branch once the mentor answers.
    """
    if category is Category.EWS:
        return HUNDRED, EWS_OTHER_HEADS_PCT, False
    stacked = category_pct + sibling_pct
    return min(stacked, COMBINED_CAP_PCT), ZERO, stacked > COMBINED_CAP_PCT


def concession_profile(registry, student_id, as_of_date):
    """Concession percentages for one student on a given date.

    Call with each installment's due date to get re-ranking after a withdrawal.
    """
    student = registry.get(student_id)
    rank = registry.sibling_rank(student_id, as_of_date)
    category = highest_category(student)
    category_pct = CATEGORY_TUITION_PCT.get(category, ZERO)
    sibling_pct = sibling_pct_for_rank(rank)

    tuition_pct, other_pct, cap_applied = _combine(category, category_pct, sibling_pct)

    return StudentConcessionProfile(
        student_id=student_id,
        applied_category=category,
        sibling_rank=rank,
        category_pct=category_pct,
        sibling_pct=sibling_pct,
        tuition_discount_pct=tuition_pct,
        other_heads_discount_pct=other_pct,
        cap_applied=cap_applied,
        ews_standalone=category is Category.EWS,
    )


def calculate_fee(profile, tuition, development, lab, activity, exam):
    """Apply a profile to annual head amounts (all non-negative Decimals)."""
    amounts = (tuition, development, lab, activity, exam)
    for amount in amounts:
        if not isinstance(amount, Decimal) or not amount.is_finite() or amount < 0:
            raise ValueError("fee amounts must be non-negative Decimal values")

    other_heads = development + lab + activity + exam
    tuition_off = tuition * profile.tuition_discount_pct / HUNDRED
    other_off = other_heads * profile.other_heads_discount_pct / HUNDRED
    reductions = {
        name: amount * profile.other_heads_discount_pct / HUNDRED
        for name, amount in (("development", development), ("lab", lab),
                             ("activity", activity), ("exam", exam))
    }

    return CalculatedFee(
        student_id=profile.student_id,
        tuition_before_discount=tuition,
        category_pct=profile.category_pct,
        sibling_pct=profile.sibling_pct,
        combined_pct=profile.tuition_discount_pct,
        tuition_concession=tuition_off,
        net_tuition=tuition - tuition_off,
        other_heads_before_discount=other_heads,
        other_heads_concession=other_off,
        non_tuition_total=other_heads - other_off,
        cap_pct=profile.cap_pct,
        cap_applied=profile.cap_applied,
        head_reductions=reductions,
    )


def pct_to_rate(pct):
    """Whole-number percentage to Decimal fraction. The only place this happens."""
    if not isinstance(pct, Decimal) or not ZERO <= pct <= HUNDRED:
        raise ValueError(f"percentage must be a Decimal between 0 and 100, got {pct!r}")
    return pct / HUNDRED


def concession_result(registry, student_id, as_of_date):
    """Profile as the shared ConcessionResult contract (rates are fractions)."""
    profile = concession_profile(registry, student_id, as_of_date)
    return ConcessionResult(
        student_id,
        category_rate=pct_to_rate(profile.category_pct),
        sibling_rate=pct_to_rate(profile.sibling_pct),
        combined_rate=pct_to_rate(profile.tuition_discount_pct),
        other_heads_rate=pct_to_rate(profile.other_heads_discount_pct),
    )


def concession_timeline(registry, student_id, due_dates):
    """(due_date, profile) for each installment date, in date order.

    Ranks are evaluated at each due date, so a withdrawal only changes the
    installments due after it and earlier charges stay as billed (BR-02, E04).
    Hand the dates of any plan (TERM, MONTHLY, ANNUAL) to this function.
    """
    return [(due, concession_profile(registry, student_id, due))
            for due in sorted(due_dates)]
