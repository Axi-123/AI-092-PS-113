"""Shared domain models, enums, and Decimal currency helpers for PS-113."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from enum import Enum
from typing import Any, Mapping, Optional, Union

CENT = Decimal("0.01")
ZERO = Decimal("0.00")

DecimalInput = Union[Decimal, int, str]
DateInput = Union[date, str]


def to_decimal(value: DecimalInput, *, field_name: str = "amount") -> Decimal:
    """Convert int, numeric string, or Decimal to Decimal; reject binary floats."""
    if isinstance(value, bool):
        raise TypeError(f"{field_name} cannot be a boolean.")
    if isinstance(value, float):
        raise TypeError(
            f"{field_name} must be Decimal, int, or str (binary float is not allowed)."
        )
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError(f"{field_name} must be a finite Decimal.")
        return value
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, str):
        cleaned = value.strip().replace(",", "")
        if not cleaned:
            raise ValueError(f"{field_name} cannot be an empty string.")
        try:
            parsed = Decimal(cleaned)
        except InvalidOperation as exc:
            raise ValueError(f"Invalid decimal value for {field_name}: {value!r}") from exc
        if not parsed.is_finite():
            raise ValueError(f"{field_name} must be finite.")
        return parsed
    raise TypeError(f"Unsupported type for {field_name}: {type(value).__name__}")


def round_currency(value: Decimal, quantum: Decimal = CENT) -> Decimal:
    """Round a Decimal monetary amount using standard financial half-up rounding."""
    return value.quantize(quantum, rounding=ROUND_HALF_UP)


def parse_iso_date(value: DateInput, *, field_name: str = "date") -> date:
    """Parse an ISO-8601 date string (YYYY-MM-DD) or return a date object directly."""
    if isinstance(value, date):
        # Note: datetime is a subclass of date; normalize if someone passes datetime
        return date(value.year, value.month, value.day)
    if isinstance(value, str):
        try:
            return date.fromisoformat(value.strip())
        except ValueError as exc:
            raise ValueError(
                f"Invalid ISO date for {field_name}: {value!r} (expected YYYY-MM-DD)."
            ) from exc
    raise TypeError(f"Unsupported type for {field_name}: {type(value).__name__}")


class PlanType(str, Enum):
    """Supported installment payment plans under BR-01."""

    ANNUAL = "ANNUAL"
    TERM = "TERM"
    MONTHLY = "MONTHLY"

    @classmethod
    def coerce(cls, value: Union["PlanType", str]) -> "PlanType":
        if isinstance(value, cls):
            return value
        if isinstance(value, str):
            normalized = value.strip().upper()
            try:
                return cls(normalized)
            except ValueError as exc:
                raise ValueError(
                    f"Unknown payment plan {value!r}; expected one of ANNUAL, TERM, MONTHLY."
                ) from exc
        raise TypeError(f"Unsupported plan type: {type(value).__name__}")


class InstallmentStatus(str, Enum):
    """Lifecycle status of an installment record."""

    PENDING = "PENDING"
    PARTIALLY_PAID = "PARTIALLY_PAID"
    PAID = "PAID"
    OVERDUE = "OVERDUE"
    VOID = "VOID"


class HostelRoomType(str, Enum):
    """Hostel accommodation tiers under BR-05."""

    SHARED = "SHARED"
    SINGLE = "SINGLE"

    @classmethod
    def coerce(cls, value: Union["HostelRoomType", str]) -> "HostelRoomType":
        if isinstance(value, cls):
            return value
        if isinstance(value, str):
            normalized = value.strip().upper()
            try:
                return cls(normalized)
            except ValueError as exc:
                raise ValueError(
                    f"Unknown hostel room type {value!r}; expected SHARED or SINGLE."
                ) from exc
        raise TypeError(f"Unsupported room type: {type(value).__name__}")


@dataclass(frozen=True)
class Student:
    """Shared Student integration model."""

    student_id: str
    name: str
    grade: str
    section: str
    admission_date: date
    sibling_group_id: Optional[str] = None
    category: str = "GENERAL"
    prior_year_percentage: Optional[Decimal] = None
    status: str = "ACTIVE"

    def __post_init__(self) -> None:
        if not self.student_id.strip():
            raise ValueError("student_id cannot be empty.")
        object.__setattr__(self, "grade", str(self.grade).strip())
        object.__setattr__(
            self,
            "admission_date",
            parse_iso_date(self.admission_date, field_name="admission_date"),
        )
        if self.prior_year_percentage is not None:
            object.__setattr__(
                self,
                "prior_year_percentage",
                to_decimal(self.prior_year_percentage, field_name="prior_year_percentage"),
            )


@dataclass(frozen=True)
class FeeStructure:
    """Grade-wise fee structure (INR, Decimal) matching shared contract."""

    grade: str
    tuition: Decimal
    development: Decimal
    lab: Decimal
    activity: Decimal
    exam: Decimal
    currency: str = "INR"

    def __post_init__(self) -> None:
        grade_clean = str(self.grade).strip()
        if not grade_clean:
            raise ValueError("FeeStructure.grade cannot be empty.")
        object.__setattr__(self, "grade", grade_clean)
        for attr in ("tuition", "development", "lab", "activity", "exam"):
            val = round_currency(to_decimal(getattr(self, attr), field_name=attr))
            if val < ZERO:
                raise ValueError(f"FeeStructure.{attr} cannot be negative: {val}")
            object.__setattr__(self, attr, val)

    @property
    def non_tuition_total(self) -> Decimal:
        """Sum of non-tuition fee heads in the base card."""
        return self.development + self.lab + self.activity + self.exam

    @property
    def gross_annual_total(self) -> Decimal:
        """Total gross fee before concessions, plan discount, or admission fee."""
        return self.tuition + self.non_tuition_total


@dataclass(frozen=True)
class ConcessionResult:
    """Input contract accepted from Ashwin's concession module (BR-02, BR-03, BR-12).

    Rates are expressed as Decimal fractions in [0, 1], e.g. Decimal("0.20") for 20%.
    `other_heads_rate` supports EWS 50% discount on non-tuition standard heads (BR-03).
    """

    student_id: str
    category_rate: Decimal = ZERO
    sibling_rate: Decimal = ZERO
    combined_rate: Optional[Decimal] = None
    net_tuition: Optional[Decimal] = None
    other_heads_rate: Decimal = ZERO

    def __post_init__(self) -> None:
        if not self.student_id.strip():
            raise ValueError("ConcessionResult.student_id cannot be empty.")
        cat = to_decimal(self.category_rate, field_name="category_rate")
        sib = to_decimal(self.sibling_rate, field_name="sibling_rate")
        other_r = to_decimal(self.other_heads_rate, field_name="other_heads_rate")
        if not (ZERO <= cat <= Decimal("1")):
            raise ValueError(f"category_rate must be between 0 and 1, got {cat}")
        if not (ZERO <= sib <= Decimal("1")):
            raise ValueError(f"sibling_rate must be between 0 and 1, got {sib}")
        if not (ZERO <= other_r <= Decimal("1")):
            raise ValueError(f"other_heads_rate must be between 0 and 1, got {other_r}")
        if self.combined_rate is None:
            comb = min(Decimal("1"), cat + sib)
        else:
            comb = to_decimal(self.combined_rate, field_name="combined_rate")
        if not (ZERO <= comb <= Decimal("1")):
            raise ValueError(f"combined_rate must be between 0 and 1, got {comb}")
        object.__setattr__(self, "category_rate", cat)
        object.__setattr__(self, "sibling_rate", sib)
        object.__setattr__(self, "combined_rate", comb)
        object.__setattr__(self, "other_heads_rate", other_r)
        if self.net_tuition is not None:
            nt = round_currency(to_decimal(self.net_tuition, field_name="net_tuition"))
            if nt < ZERO:
                raise ValueError(f"net_tuition cannot be negative: {nt}")
            object.__setattr__(self, "net_tuition", nt)

    @classmethod
    def coerce(
        cls,
        concession: Optional[Union["ConcessionResult", Mapping[str, Any]]],
        *,
        student_id: str,
    ) -> "ConcessionResult":
        """Normalize None, a mapping (including StudentConcessionProfile keys), or ConcessionResult."""
        if concession is None:
            return cls(student_id=student_id)
        if isinstance(concession, cls):
            if concession.student_id != student_id:
                raise ValueError(
                    f"Concession student_id {concession.student_id!r} does not match "
                    f"student_id {student_id!r}."
                )
            return concession
        if isinstance(concession, Mapping):
            cid = str(concession.get("student_id", student_id))
            if cid != student_id:
                raise ValueError(
                    f"Concession student_id {cid!r} does not match student_id {student_id!r}."
                )
            combined = concession.get(
                "combined_rate", concession.get("tuition_discount_pct")
            )
            other_r = concession.get(
                "other_heads_rate", concession.get("other_heads_discount_pct", ZERO)
            )
            return cls(
                student_id=cid,
                category_rate=concession.get("category_rate", ZERO),
                sibling_rate=concession.get("sibling_rate", ZERO),
                combined_rate=combined,
                net_tuition=concession.get("net_tuition"),
                other_heads_rate=other_r,
            )
        raise TypeError(f"Unsupported concession input type: {type(concession).__name__}")


@dataclass(frozen=True)
class CalculatedFee:
    """Annual fee breakdown matching the shared integration contract.

    Note: `net_tuition` is post-concession tuition BEFORE the annual-plan 3% discount.
    `plan_discount` is subtracted from `net_tuition` when computing `annual_total`.
    """

    student_id: str
    tuition_before_discount: Decimal
    category_rate: Decimal
    sibling_rate: Decimal
    combined_rate: Decimal
    net_tuition: Decimal
    non_tuition_total: Decimal
    plan_discount: Decimal
    annual_total: Decimal
    plan: Optional[PlanType] = None
    admission_fee: Decimal = ZERO
    head_breakdown: dict[str, Decimal] = field(default_factory=dict)
    proration_months: Optional[int] = None
    total_calendar_months: Optional[int] = None
    included_start_month: Optional[tuple[int, int]] = None

    @property
    def net_tuition_after_plan_discount(self) -> Decimal:
        """Tuition payable after both concessions and plan discount."""
        return round_currency(self.net_tuition - self.plan_discount)

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a plain dict for downstream modules and fixtures."""
        return {
            "student_id": self.student_id,
            "tuition_before_discount": str(self.tuition_before_discount),
            "category_rate": str(self.category_rate),
            "sibling_rate": str(self.sibling_rate),
            "combined_rate": str(self.combined_rate),
            "net_tuition": str(self.net_tuition),
            "non_tuition_total": str(self.non_tuition_total),
            "plan_discount": str(self.plan_discount),
            "annual_total": str(self.annual_total),
            "plan": self.plan.value if self.plan else None,
            "admission_fee": str(self.admission_fee),
            "head_breakdown": {k: str(v) for k, v in self.head_breakdown.items()},
        }


@dataclass(frozen=True)
class Installment:
    """Installment record exposed as stable input to Axilia's payment module."""

    installment_id: str
    student_id: str
    due_date: date
    tuition_due: Decimal
    other_heads_due: Decimal
    add_ons_due: Decimal = ZERO
    late_fee_due: Decimal = ZERO
    paid_amount: Decimal = ZERO
    status: InstallmentStatus = InstallmentStatus.PENDING
    label: str = ""
    billing_months: tuple[tuple[int, int], ...] = ()

    @property
    def total_due(self) -> Decimal:
        """Total scheduled charges for this installment (before subtracting payments)."""
        return round_currency(
            self.tuition_due + self.other_heads_due + self.add_ons_due + self.late_fee_due
        )

    @property
    def balance_due(self) -> Decimal:
        """Remaining unpaid balance for this installment."""
        return round_currency(self.total_due - self.paid_amount)

    def to_dict(self) -> dict[str, Any]:
        """Serialize installment to a JSON/CSV-friendly dictionary."""
        return {
            "installment_id": self.installment_id,
            "student_id": self.student_id,
            "due_date": self.due_date.isoformat(),
            "tuition_due": str(self.tuition_due),
            "other_heads_due": str(self.other_heads_due),
            "add_ons_due": str(self.add_ons_due),
            "late_fee_due": str(self.late_fee_due),
            "paid_amount": str(self.paid_amount),
            "total_due": str(self.total_due),
            "balance_due": str(self.balance_due),
            "status": self.status.value,
            "label": self.label,
        }


@dataclass(frozen=True)
class AddOnCharge:
    """Date-effective monthly add-on charge generated by transport or hostel."""

    student_id: str
    addon_type: str  # "TRANSPORT" or "HOSTEL"
    billing_year: int
    billing_month: int
    effective_date: date
    amount: Decimal
    is_prorated_half_month: bool = False
    description: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "student_id": self.student_id,
            "addon_type": self.addon_type,
            "billing_period": f"{self.billing_year:04d}-{self.billing_month:02d}",
            "effective_date": self.effective_date.isoformat(),
            "amount": str(self.amount),
            "is_prorated_half_month": self.is_prorated_half_month,
            "description": self.description,
        }
