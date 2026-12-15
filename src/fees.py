"""Fee-card CSV loading, head-based annual fee calculation, and mid-year entry-point."""

from __future__ import annotations

import csv
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Any, Mapping, Optional, Union

from src.models import (
    CalculatedFee,
    ConcessionResult,
    DateInput,
    DecimalInput,
    FeeStructure,
    PlanType,
    Student,
    ZERO,
    parse_iso_date,
    round_currency,
    to_decimal,
)

ANNUAL_PLAN_DISCOUNT_RATE = Decimal("0.03")
ADMISSION_FEE = Decimal("10000.00")


class UnknownGradeError(KeyError):
    """Raised when a requested grade is missing from the loaded fee cards."""


class ProrationCalendar(str, Enum):
    """Calendar basis for mid-year proration under BR-08.

    ACADEMIC_YEAR_12: April through March (12 months), matching standard academic year.
    BILLING_10: April through January (10 billing months), matching MONTHLY installment span.
    """

    ACADEMIC_YEAR_12 = "ACADEMIC_YEAR_12"
    BILLING_10 = "BILLING_10"


def load_fee_cards_csv(csv_path: Union[str, Path]) -> dict[str, FeeStructure]:
    """Load grade-wise fee cards from an official CSV file.

    Expected columns: grade, tuition, development, lab, activity, exam (optional: currency).
    """
    path = Path(csv_path)
    if not path.is_file():
        raise FileNotFoundError(f"Fee-card CSV file not found: {path}")

    required_cols = {"grade", "tuition", "development", "lab", "activity", "exam"}
    fee_cards: dict[str, FeeStructure] = {}

    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"Fee-card CSV is empty: {path}")
        normalized_headers = {col.strip().lower() for col in reader.fieldnames if col}
        missing = required_cols - normalized_headers
        if missing:
            raise ValueError(
                f"Fee-card CSV {path} missing required columns: {sorted(missing)}"
            )

        for row_num, raw_row in enumerate(reader, start=2):
            row = {
                k.strip().lower(): (v.strip() if v is not None else "")
                for k, v in raw_row.items()
                if k is not None
            }
            grade = row.get("grade", "")
            if not grade:
                raise ValueError(f"Blank grade in fee-card CSV {path} at row {row_num}.")
            if grade in fee_cards:
                raise ValueError(
                    f"Duplicate grade {grade!r} in fee-card CSV {path} at row {row_num}."
                )
            currency = row.get("currency", "") or "INR"
            fee_cards[grade] = FeeStructure(
                grade=grade,
                tuition=row["tuition"],
                development=row["development"],
                lab=row["lab"],
                activity=row["activity"],
                exam=row["exam"],
                currency=currency,
            )

    if not fee_cards:
        raise ValueError(f"Fee-card CSV contains no data rows: {path}")
    return fee_cards


def get_fee_card(
    fee_cards: Mapping[str, FeeStructure],
    grade: str,
) -> FeeStructure:
    """Lookup a FeeStructure by grade; fail clearly if unknown."""
    key = str(grade).strip()
    if key not in fee_cards:
        available = ", ".join(sorted(fee_cards.keys()))
        raise UnknownGradeError(
            f"Unknown grade {grade!r} in fee cards. Available grades: [{available}]"
        )
    return fee_cards[key]


def _resolve_student_and_fee_card(
    student_or_id: Union[Student, str],
    fee_source: Union[FeeStructure, Mapping[str, FeeStructure]],
    grade: Optional[str] = None,
) -> tuple[str, FeeStructure]:
    if isinstance(student_or_id, Student):
        student_id = student_or_id.student_id
        resolved_grade = grade or student_or_id.grade
    else:
        student_id = str(student_or_id).strip()
        if not student_id:
            raise ValueError("student_id cannot be empty.")
        resolved_grade = grade

    if isinstance(fee_source, FeeStructure):
        fee_card = fee_source
    elif isinstance(fee_source, Mapping):
        if resolved_grade is None:
            raise ValueError(
                "grade must be supplied when passing a fee-card mapping and string student_id."
            )
        fee_card = get_fee_card(fee_source, resolved_grade)
    else:
        raise TypeError(
            f"fee_source must be FeeStructure or Mapping[str, FeeStructure], got {type(fee_source).__name__}"
        )
    return student_id, fee_card


def _apply_concession_and_plan(
    *,
    student_id: str,
    tuition_gross: Decimal,
    development: Decimal,
    lab: Decimal,
    activity: Decimal,
    exam: Decimal,
    admission_fee: Decimal,
    concession: Optional[Union[ConcessionResult, Mapping[str, Any]]],
    plan: Union[PlanType, str],
    allow_precomputed_net_tuition: bool = True,
    proration_months: Optional[int] = None,
    total_calendar_months: Optional[int] = None,
    included_start_month: Optional[tuple[int, int]] = None,
) -> CalculatedFee:
    """Apply BR-12 precedence: concessions -> annual plan discount -> totals."""
    plan_enum = PlanType.coerce(plan)
    concession_obj = ConcessionResult.coerce(concession, student_id=student_id)

    # Step 1: Concessions (accepted from Ashwin's module, never recomputed here)
    if allow_precomputed_net_tuition and concession_obj.net_tuition is not None:
        net_tuition = concession_obj.net_tuition
    else:
        net_tuition = round_currency(
            tuition_gross * (Decimal("1") - concession_obj.combined_rate)
        )

    # Step 2: Plan discount (BR-01: 3% of net_tuition for ANNUAL only)
    if plan_enum == PlanType.ANNUAL:
        plan_discount = round_currency(net_tuition * ANNUAL_PLAN_DISCOUNT_RATE)
    else:
        plan_discount = ZERO

    net_tuition_payable = round_currency(net_tuition - plan_discount)

    # Apply other-heads concession rate (e.g., EWS 50% on standard heads; never on admission_fee)
    other_factor = Decimal("1") - concession_obj.other_heads_rate
    net_development = round_currency(development * other_factor)
    net_lab = round_currency(lab * other_factor)
    net_activity = round_currency(activity * other_factor)
    net_exam = round_currency(exam * other_factor)

    non_tuition_total = round_currency(
        net_development + net_lab + net_activity + net_exam + admission_fee
    )
    annual_total = round_currency(net_tuition_payable + non_tuition_total)

    head_breakdown: dict[str, Decimal] = {
        "tuition_gross": tuition_gross,
        "tuition_after_concession": net_tuition,
        "plan_discount": plan_discount,
        "tuition_net_payable": net_tuition_payable,
        "development": net_development,
        "lab": net_lab,
        "activity": net_activity,
        "exam": net_exam,
        "admission_fee": admission_fee,
        "other_heads_discount_rate": concession_obj.other_heads_rate,
    }

    return CalculatedFee(
        student_id=student_id,
        tuition_before_discount=tuition_gross,
        category_rate=concession_obj.category_rate,
        sibling_rate=concession_obj.sibling_rate,
        combined_rate=concession_obj.combined_rate,
        net_tuition=net_tuition,
        non_tuition_total=non_tuition_total,
        plan_discount=plan_discount,
        annual_total=annual_total,
        plan=plan_enum,
        admission_fee=admission_fee,
        head_breakdown=head_breakdown,
        proration_months=proration_months,
        total_calendar_months=total_calendar_months,
        included_start_month=included_start_month,
    )


def calculate_annual_fee(
    student_or_id: Union[Student, str],
    fee_source: Union[FeeStructure, Mapping[str, FeeStructure]],
    concession: Optional[Union[ConcessionResult, Mapping[str, Any]]] = None,
    plan: Union[PlanType, str] = PlanType.TERM,
    *,
    grade: Optional[str] = None,
    include_admission_fee: bool = False,
    admission_fee: Optional[DecimalInput] = None,
) -> CalculatedFee:
    """Compute the annual fee breakdown for a full-year student (BR-01, BR-12)."""
    student_id, fee_card = _resolve_student_and_fee_card(
        student_or_id, fee_source, grade=grade
    )
    resolved_admission_fee = (
        round_currency(to_decimal(admission_fee, field_name="admission_fee"))
        if admission_fee is not None
        else (ADMISSION_FEE if include_admission_fee else ZERO)
    )
    if resolved_admission_fee < ZERO:
        raise ValueError(f"admission_fee cannot be negative: {resolved_admission_fee}")

    return _apply_concession_and_plan(
        student_id=student_id,
        tuition_gross=fee_card.tuition,
        development=fee_card.development,
        lab=fee_card.lab,
        activity=fee_card.activity,
        exam=fee_card.exam,
        admission_fee=resolved_admission_fee,
        concession=concession,
        plan=plan,
        allow_precomputed_net_tuition=True,
    )


def annual_fee_breakdown(
    student_or_id: Union[Student, str],
    fee_source: Union[FeeStructure, Mapping[str, FeeStructure]],
    concession: Optional[Union[ConcessionResult, Mapping[str, Any]]] = None,
    plan: Union[PlanType, str] = PlanType.TERM,
    *,
    grade: Optional[str] = None,
    include_admission_fee: bool = False,
    admission_fee: Optional[DecimalInput] = None,
) -> CalculatedFee:
    """Agreed integration alias for calculate_annual_fee."""
    return calculate_annual_fee(
        student_or_id=student_or_id,
        fee_source=fee_source,
        concession=concession,
        plan=plan,
        grade=grade,
        include_admission_fee=include_admission_fee,
        admission_fee=admission_fee,
    )


def _calendar_months_for_year(
    academic_year: int,
    calendar: ProrationCalendar,
) -> list[tuple[int, int]]:
    if calendar == ProrationCalendar.ACADEMIC_YEAR_12:
        return [(academic_year, m) for m in range(4, 13)] + [
            (academic_year + 1, m) for m in (1, 2, 3)
        ]
    if calendar == ProrationCalendar.BILLING_10:
        return [(academic_year, m) for m in range(4, 13)] + [(academic_year + 1, 1)]
    raise ValueError(f"Unsupported ProrationCalendar: {calendar}")


def compute_mid_year_proration_window(
    admission_date: DateInput,
    academic_year: int,
    *,
    calendar: ProrationCalendar = ProrationCalendar.BILLING_10,
    allow_prior_year_as_full: bool = False,
) -> tuple[tuple[int, int], int, int]:
    """Return (included_start_month, remaining_months, total_calendar_months).

    Under BR-08: admission on or before the 15th includes the admission month;
    admission on or after the 16th starts billing from the following month.
    Dates before the academic year start or whose effective start falls past
    the academic year end raise ValueError (unless allow_prior_year_as_full=True).
    """
    adm = parse_iso_date(admission_date, field_name="admission_date")
    months = _calendar_months_for_year(academic_year, calendar)
    total_months = len(months)

    year_start = months[0]
    if (adm.year, adm.month) < year_start:
        if allow_prior_year_as_full:
            return year_start, total_months, total_months
        raise ValueError(
            f"Admission date {adm.isoformat()} falls before academic year "
            f"{academic_year}-{academic_year + 1} start ({year_start[0]:04d}-{year_start[1]:02d})."
        )

    if adm.day <= 15:
        included_start = (adm.year, adm.month)
    else:
        if adm.month == 12:
            included_start = (adm.year + 1, 1)
        else:
            included_start = (adm.year, adm.month + 1)

    if included_start not in months:
        raise ValueError(
            f"Admission date {adm.isoformat()} yields start month {included_start}, "
            f"which falls outside academic year {academic_year}-{academic_year + 1} "
            f"({calendar.value})."
        )

    start_index = months.index(included_start)
    remaining_months = total_months - start_index
    return included_start, remaining_months, total_months


def calculate_mid_year_fee(
    student_or_id: Union[Student, str],
    fee_source: Union[FeeStructure, Mapping[str, FeeStructure]],
    admission_date: Optional[DateInput] = None,
    concession: Optional[Union[ConcessionResult, Mapping[str, Any]]] = None,
    plan: Union[PlanType, str] = PlanType.TERM,
    *,
    academic_year: int = 2026,
    grade: Optional[str] = None,
    include_admission_fee: bool = True,
    admission_fee: Optional[DecimalInput] = None,
    calendar: ProrationCalendar = ProrationCalendar.BILLING_10,
    allow_prior_year_as_full: bool = False,
) -> CalculatedFee:
    """Mid-year admission fee calculation (BR-08, BR-12).

    - Admission on/before 15th counts the admission month; after 15th starts next month.
    - Tuition, lab, activity, and exam heads are pro-rated by remaining_months / total_months.
    - Development fee is NOT pro-rated.
    - Admission fee is fixed at INR 10,000 (not pro-rated) when include_admission_fee is True.
    - Concessions (by rate) apply to pro-rated tuition; ANNUAL 3% applies to net_tuition.
    """
    student_id, fee_card = _resolve_student_and_fee_card(
        student_or_id, fee_source, grade=grade
    )
    resolved_adm_date = (
        student_or_id.admission_date
        if admission_date is None and isinstance(student_or_id, Student)
        else admission_date
    )
    if resolved_adm_date is None:
        raise ValueError(
            "admission_date is required when student_or_id is not a Student instance."
        )

    included_start, remaining_months, total_months = compute_mid_year_proration_window(
        resolved_adm_date,
        academic_year,
        calendar=calendar,
        allow_prior_year_as_full=allow_prior_year_as_full,
    )

    ratio = Decimal(remaining_months) / Decimal(total_months)
    prorated_tuition = round_currency(fee_card.tuition * ratio)
    prorated_lab = round_currency(fee_card.lab * ratio)
    prorated_activity = round_currency(fee_card.activity * ratio)
    prorated_exam = round_currency(fee_card.exam * ratio)
    development = fee_card.development  # BR-08: development fee not pro-rated

    resolved_admission_fee = (
        round_currency(to_decimal(admission_fee, field_name="admission_fee"))
        if admission_fee is not None
        else (ADMISSION_FEE if include_admission_fee else ZERO)
    )
    if resolved_admission_fee < ZERO:
        raise ValueError(f"admission_fee cannot be negative: {resolved_admission_fee}")

    return _apply_concession_and_plan(
        student_id=student_id,
        tuition_gross=prorated_tuition,
        development=development,
        lab=prorated_lab,
        activity=prorated_activity,
        exam=prorated_exam,
        admission_fee=resolved_admission_fee,
        concession=concession,
        plan=plan,
        allow_precomputed_net_tuition=False,
        proration_months=remaining_months,
        total_calendar_months=total_months,
        included_start_month=included_start,
    )


def mid_year_fee_breakdown(
    student_or_id: Union[Student, str],
    fee_source: Union[FeeStructure, Mapping[str, FeeStructure]],
    admission_date: Optional[DateInput] = None,
    concession: Optional[Union[ConcessionResult, Mapping[str, Any]]] = None,
    plan: Union[PlanType, str] = PlanType.TERM,
    *,
    academic_year: int = 2026,
    grade: Optional[str] = None,
    include_admission_fee: bool = True,
    admission_fee: Optional[DecimalInput] = None,
    calendar: ProrationCalendar = ProrationCalendar.BILLING_10,
    allow_prior_year_as_full: bool = False,
) -> CalculatedFee:
    """Alias for calculate_mid_year_fee."""
    return calculate_mid_year_fee(
        student_or_id=student_or_id,
        fee_source=fee_source,
        admission_date=admission_date,
        concession=concession,
        plan=plan,
        academic_year=academic_year,
        grade=grade,
        include_admission_fee=include_admission_fee,
        admission_fee=admission_fee,
        calendar=calendar,
    )
