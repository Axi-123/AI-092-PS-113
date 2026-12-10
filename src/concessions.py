"""Category and sibling concessions (BR-02, BR-03, BR-12 steps 1-3).

All percentages are whole-number percentages held as Decimal (10 means 10%).
Amounts are not rounded here.
"""

from dataclasses import dataclass
from decimal import Decimal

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


def concession_profile(registry, student_id, as_of_date):
    """Concession percentages for one student on a given date.

    Call with each installment's due date to get re-ranking after a withdrawal.
    """
    student = registry.get(student_id)
    rank = registry.sibling_rank(student_id, as_of_date)
    category = highest_category(student)
    category_pct = CATEGORY_TUITION_PCT.get(category, ZERO)
    sibling_pct = sibling_pct_for_rank(rank)

    if category is Category.EWS:
        # Standalone statutory waiver: exempt from the cap (needs mentor review).
        tuition_pct = HUNDRED
        other_pct = EWS_OTHER_HEADS_PCT
    else:
        tuition_pct = min(category_pct + sibling_pct, COMBINED_CAP_PCT)
        other_pct = ZERO

    return StudentConcessionProfile(
        student_id=student_id,
        applied_category=category,
        sibling_rank=rank,
        category_pct=category_pct,
        sibling_pct=sibling_pct,
        tuition_discount_pct=tuition_pct,
        other_heads_discount_pct=other_pct,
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
    )
