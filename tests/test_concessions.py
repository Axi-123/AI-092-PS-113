from datetime import date
from decimal import Decimal

import pytest

from src.concessions import calculate_fee, concession_profile
from src.students import Category, Student, StudentRegistry, StudentStatus

AS_OF = date(2026, 4, 10)


def make(student_id, year=2020, **overrides):
    fields = dict(name="Test", grade="6", section="A",
                  admission_date=date(year, 4, 1), sibling_group_id="G1")
    fields.update(overrides)
    return Student(student_id=student_id, **fields)


def family(third=None, first=None):
    return StudentRegistry([
        make("S1", 2018, **(first or {})),
        make("S2", 2019),
        make("S3", 2020, **(third or {})),
    ])


def single(**overrides):
    registry = StudentRegistry([make("S1", sibling_group_id=None, **overrides)])
    return concession_profile(registry, "S1", AS_OF)


def test_a01_single_child_without_category():
    profile = single()
    assert profile.sibling_pct == 0
    assert profile.tuition_discount_pct == 0


@pytest.mark.parametrize("student_id, expected", [
    ("S1", "0"),
    ("S2", "10"),  # A02
    ("S3", "20"),  # A03
])
def test_a02_a03_sibling_tiers(student_id, expected):
    profile = concession_profile(family(), student_id, AS_OF)
    assert profile.tuition_discount_pct == Decimal(expected)


def test_a04_staff_ward_third_sibling_is_capped():
    registry = family(third={"categories": {Category.STAFF_WARD}})
    profile = concession_profile(registry, "S3", AS_OF)
    fee = calculate_fee(profile, *map(Decimal, ("100000", "0", "0", "0", "0")))
    assert (profile.category_pct, profile.sibling_pct) == (50, 20)
    assert fee.combined_pct == 60
    assert fee.tuition_concession == Decimal("60000")
    assert fee.net_tuition == Decimal("40000")


@pytest.mark.parametrize("score, expected", [("89.99", "0"), ("90", "25")])
def test_a05_merit_boundary(score, expected):
    profile = single(categories={Category.MERIT}, prior_year_percentage=Decimal(score))
    assert profile.tuition_discount_pct == Decimal(expected)


def test_a06_only_highest_category_applies_before_sibling():
    registry = family(third={"categories": {Category.STAFF_WARD},
                             "prior_year_percentage": Decimal("95")})
    profile = concession_profile(registry, "S3", AS_OF)
    assert profile.applied_category is Category.STAFF_WARD
    assert profile.category_pct == 50


@pytest.mark.parametrize("registry, student_id", [
    (StudentRegistry([make("S1", categories={Category.EWS})]), "S1"),
    (family(third={"categories": {Category.EWS}}), "S3"),
])
def test_a07_ews_full_tuition_and_half_other_heads(registry, student_id):
    profile = concession_profile(registry, student_id, AS_OF)
    fee = calculate_fee(profile, *map(Decimal, ("60000", "15000", "2000", "2000", "1000")))
    assert fee.net_tuition == 0
    assert fee.other_heads_concession == Decimal("10000")
    assert fee.non_tuition_total == Decimal("10000")


def test_a08_eldest_withdrawal_reranks_from_next_installment():
    registry = family(first={"status": StudentStatus.WITHDRAWN,
                             "withdrawal_date": date(2026, 6, 1)})

    def pct(student_id, as_of):
        return concession_profile(registry, student_id, as_of).sibling_pct

    assert (pct("S2", date(2026, 4, 10)), pct("S3", date(2026, 4, 10))) == (10, 20)
    assert (pct("S2", date(2026, 8, 10)), pct("S3", date(2026, 8, 10))) == (0, 10)


@pytest.mark.parametrize("bad", [Decimal("-1"), Decimal("NaN"), 100.0])
def test_invalid_amounts_are_rejected(bad):
    zero = Decimal("0")
    with pytest.raises(ValueError):
        calculate_fee(single(), bad, zero, zero, zero, zero)


# ---- task 2: breakdown, boundary conversion, E01, end-to-end ---------------

from src.concessions import concession_result, pct_to_rate  # noqa: E402
from src.fees import calculate_annual_fee  # noqa: E402
from src.models import ConcessionResult, FeeStructure  # noqa: E402


def test_e01_staff_ward_third_sibling_breakdown():
    registry = family(third={"categories": {Category.STAFF_WARD}})
    profile = concession_profile(registry, "S3", AS_OF)
    fee = calculate_fee(profile, *map(Decimal, ("100000", "20000", "0", "0", "0")))
    assert (fee.category_pct, fee.sibling_pct, fee.combined_pct) == (50, 20, 60)
    assert fee.cap_applied and fee.cap_pct == 60
    assert fee.net_tuition == 40000 and fee.non_tuition_total == 20000


def test_br03_merit_with_second_sibling_is_under_the_cap():
    registry = StudentRegistry([make("S1", 2018), make("S2", 2019, categories={Category.MERIT},
                                                       prior_year_percentage=Decimal("90"))])
    profile = concession_profile(registry, "S2", AS_OF)
    assert profile.tuition_discount_pct == 35 and not profile.cap_applied


def test_br03_highest_category_wins_when_staff_ward_and_merit():
    registry = StudentRegistry([make("S1", sibling_group_id=None,
                                     categories={Category.STAFF_WARD, Category.MERIT},
                                     prior_year_percentage=Decimal("95"))])
    assert concession_profile(registry, "S1", AS_OF).applied_category is Category.STAFF_WARD


def test_ews_head_reductions_are_per_head():
    profile = concession_profile(StudentRegistry([make("S1", sibling_group_id=None,
                                                       categories={Category.EWS})]), "S1", AS_OF)
    fee = calculate_fee(profile, *map(Decimal, ("60000", "8000", "2000", "3000", "2000")))
    assert fee.head_reductions == {"development": 4000, "lab": 1000, "activity": 1500, "exam": 1000}
    assert profile.ews_standalone and profile.tuition_discount_pct == 100


def test_rates_are_converted_to_fractions_exactly_once():
    registry = family(third={"categories": {Category.STAFF_WARD}})
    result = concession_result(registry, "S3", AS_OF)
    assert (result.category_rate, result.sibling_rate, result.combined_rate) == (
        Decimal("0.5"), Decimal("0.2"), Decimal("0.6"))
    assert pct_to_rate(Decimal("10")) == Decimal("0.1")


@pytest.mark.parametrize("bad", [Decimal("-1"), Decimal("101"), 10, 10.0, "10"])
def test_pct_to_rate_rejects_non_percentage_input(bad):
    with pytest.raises(ValueError):
        pct_to_rate(bad)


def test_rate_representation_mismatch_is_rejected_by_shared_contract():
    with pytest.raises(ValueError, match="between 0 and 1"):
        ConcessionResult("S3", category_rate=Decimal("50"), sibling_rate=Decimal("20"))


def test_br12_end_to_end_staff_third_annual_100000_to_40000_to_38800():
    registry = family(third={"categories": {Category.STAFF_WARD}})
    card = FeeStructure("6", Decimal("100000"), Decimal("0"), Decimal("0"), Decimal("0"), Decimal("0"))
    fee = calculate_annual_fee("S3", card, concession_result(registry, "S3", AS_OF), "ANNUAL")
    assert fee.combined_rate == Decimal("0.60")
    assert fee.net_tuition == 40000                       # concessions only
    assert fee.plan_discount == 1200                      # 3% applied once, downstream
    assert fee.net_tuition_after_plan_discount == 38800
