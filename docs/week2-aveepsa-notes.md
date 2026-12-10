# Week 2 Module Notes — Fees, Installments & Add-ons (PS-113)

- **Owner:** Aveepsa Hatua (Register No. 2462319, Team AI-092)
- **Scope:** Week 2 core flows and happy-path/acceptance tests (`BR-01`, `BR-04`, `BR-05`, `BR-08`, `BR-12`) using `Decimal` arithmetic, ISO-8601 dates, and explicit `as_of_date` inputs.

---

## 1. Delivered Files

- `src/models.py` — Shared integration dataclasses (`Student`, `FeeStructure`, `ConcessionResult`, `CalculatedFee`, `Installment`, `AddOnCharge`), enums (`PlanType`, `InstallmentStatus`, `HostelRoomType`), and strict `Decimal`/date helpers (binary `float` inputs rejected).
- `src/fees.py` — Official fee-card CSV loader (`load_fee_cards_csv`), head-based annual calculation (`calculate_annual_fee` / `annual_fee_breakdown`), and mid-year admission entry point (`calculate_mid_year_fee` / `mid_year_fee_breakdown`).
- `src/installments.py` — `ANNUAL`, `TERM`, and `MONTHLY` schedule generation (`generate_installment_schedule`), plan-change enforcement (`change_payment_plan`), and payment-ready export (`serialize_schedule_for_payments`).
- `src/addons.py` — Transport CSV rate-card loader (`load_transport_rates_csv`), transport/hostel date-effective booking and half-month proration (`book_transport`, `book_hostel`), one-time security deposit & withdrawal settlement (`process_hostel_withdrawal`), and schedule attachment (`attach_addons_to_schedule`, `allocate_addons_with_audit`).
- `data/fee_cards.csv`, `data/transport_rates.csv`, `examples/demo_schedule.py` — Sample official CSVs and deterministic CLI demonstration across `ANNUAL`, `TERM`, and `MONTHLY` plans.
- `tests/test_fees.py`, `tests/test_installments.py`, `tests/test_addons.py` — Unit and acceptance test suite (`V01`–`V08`).

---

## 2. Integration API Summary

### Input Contract (from Ashwin's Concession Module — BR-12)
`calculate_annual_fee` / `annual_fee_breakdown` and `calculate_mid_year_fee` accept either a `ConcessionResult` instance or a `Mapping[str, Any]` with:
- `student_id`: `str`
- `category_rate`: `Decimal` fraction in `[0, 1]`
- `sibling_rate`: `Decimal` fraction in `[0, 1]`
- `combined_rate`: optional `Decimal` fraction in `[0, 1]`
- `net_tuition`: optional `Decimal` (for full-year calculations, accepted directly when provided; for mid-year proration, `combined_rate` is applied to pro-rated tuition)

Concessions are never recomputed inside Aveepsa's module.

### Output Contract (to Axilia's Payment Module)
- `CalculatedFee` fields: `student_id`, `tuition_before_discount`, `category_rate`, `sibling_rate`, `combined_rate`, `net_tuition` (post-concession, pre-plan-discount), `non_tuition_total`, `plan_discount`, `annual_total`.
- `Installment` fields: `installment_id`, `student_id`, `due_date`, `tuition_due`, `other_heads_due`, `add_ons_due`, `late_fee_due`, `paid_amount`, `status` (plus `.total_due` and `.balance_due` properties).
- `serialize_schedule_for_payments(schedule, as_of_date=...)` returns a list of ISO-date / string-Decimal dictionaries with status evaluated strictly against the caller-supplied `as_of_date` (zero reliance on the system clock).
- Hostel security deposit is tracked separately in `HostelAccount` (`security_deposit`, `security_deposit_due_now`, `deposit_refunded`) and is **never** folded into `tuition_due` or `other_heads_due`.

---

## 3. Worked Fee Examples (Observed from `examples/demo_schedule.py` & Tests)

### Example A — Grade 6 Full-Year Student with 15% Concession (`STU-2026-001`)
- Base Grade 6 Fee Card (`data/fee_cards.csv`): Tuition `60,000.00`, Development `10,000.00`, Lab `4,000.00`, Activity `3,500.00`, Exam `2,500.00` (Non-tuition = `20,000.00`).
- Ashwin Concession: `category_rate = 0.10`, `sibling_rate = 0.05`, `combined_rate = 0.15` -> `net_tuition = 51,000.00`.
- **ANNUAL:** `plan_discount = 1,530.00` (3% of `51,000.00`) -> `annual_total = 69,470.00` due `2026-04-10`.
- **TERM:** `plan_discount = 0.00` -> `annual_total = 71,000.00` split 40/30/30:
  - `2026-04-10`: Tuition `20,400.00` + Other `8,000.00` = `28,400.00`
  - `2026-08-10`: Tuition `15,300.00` + Other `6,000.00` = `21,300.00`
  - `2026-12-10`: Tuition `15,300.00` + Other `6,000.00` = `21,300.00`
- **MONTHLY:** 10 equal installments (`2026-04-10` to `2027-01-10`): Tuition `5,100.00` + Other `2,000.00` = `7,100.00`/month.
- **Add-ons:** Zone B Transport joining `2026-04-16` (`1,200.00` for Apr half-month + `2,400.00`/mo May–Jan = `22,800.00`) + Shared Hostel joining `2026-04-10` (`9,000.00`/mo Apr–Jan = `90,000.00`, undiscounted) = `112,800.00` total add-ons, plus separate one-time `9,000.00` hostel security deposit.

### Example B — Rounding Residue (`V03`)
- Tuition `33,333.33`, Development `10,000.07` on `MONTHLY`:
  - Apr–Dec (9 months): Tuition `3,333.33` + Other `1,000.01` = `4,333.34`/month.
  - January (`2027-01-10`): Tuition `3,333.36` + Other `999.98` = `4,333.34` (each head sums exactly to `33,333.33` and `10,000.07`).

---

## 4. Flagged Unresolved Interpretations & Isolated Assumptions

Because `docs/week1-design.md` and `docs/business-rules.md` were not present in this workspace, the following policy points are explicitly flagged for team sign-off and isolated behind configuration/enums rather than hard-coded silently:

1. **Mid-year proration denominator (`BR-08`):**
   - *Ambiguity:* Whether remaining months are counted over a **12-month academic year (`Apr–Mar`)** or the **10-month billing cycle (`Apr–Jan`)**.
   - *Isolated choice:* `ProrationCalendar.ACADEMIC_YEAR_12` (`Apr–Mar`) is the default so admissions in Feb/Mar remain well-defined; `ProrationCalendar.BILLING_10` (`Apr–Jan`) is supported via parameter.
2. **Mid-year admission fee trigger (`BR-08`):**
   - *Ambiguity:* Whether the fixed `₹10,000` admission fee applies automatically to all mid-year admissions or only when flagged on the student/intake event.
   - *Isolated choice:* `include_admission_fee=True` by default in `calculate_mid_year_fee` and `False` by default in `calculate_annual_fee` (both explicitly toggleable).
3. **Mid-year concession vs. proration rounding order (`BR-08` & `BR-12`):**
   - *Ambiguity:* Whether tuition is pro-rated first (rounded to paise) and then multiplied by `(1 - combined_rate)`, or concession is applied first and then pro-rated.
   - *Isolated choice:* Pro-rate gross heads first, then apply Ashwin's `combined_rate`, then apply the 3% `ANNUAL` discount (`_apply_concession_and_plan`).
4. **Monthly installment due day (`BR-01`):**
   - *Ambiguity:* `BR-01` specifies `10 Apr, 10 Aug, 10 Dec` for `TERM` but does not name the day-of-month for `MONTHLY`.
   - *Isolated choice:* Default `monthly_due_day=10` (configurable parameter on `generate_installment_schedule`).
5. **Mid-month add-on installment allocation (`BR-04`, `BR-05`, Implementation Step 6):**
   - *Ambiguity:* When a student activates transport/hostel mid-month after a due date (e.g., Aug 16 after Aug 10) or on an `ANNUAL` plan (single Apr 10 installment), which installment receives the charge?
   - *Isolated choice:* Supported both via `AddOnAllocationPolicy.PERIOD_MATCH` (default, attaches to the installment covering that billing month) and `AddOnAllocationPolicy.NEXT_DUE_OR_LAST` (attaches post-due-date activations to the next upcoming installment or final installment), with an explicit audit log from `allocate_addons_with_audit`.
6. **Hostel mid-month proration & billing span (`BR-05`):**
   - *Ambiguity:* Whether hostel follows the same `<= 15th` full / `> 15th` half-month rule as transport (`BR-04`), and whether add-ons bill over 10 school months (`Apr–Jan`) or 12 months (`Apr–Mar`).
   - *Isolated choice:* Shared `calculate_prorated_monthly_charge` applies the 15th/16th rule uniformly over the 10-month billing cycle (`Apr–Jan`) by default, with `billing_months` configurable in `calculate_addon_schedule_charges`.
7. **Plan-change boundary (`BR-01`, `V08`):**
   - *Ambiguity:* "Before first due date" interpreted strictly as `as_of_date < first_due_date` (so on `2026-04-10`, the due date itself, plan change is rejected), and also blocked if any payment (`paid_amount > 0`) has already been recorded.
8. **Monetary rounding precision:**
   - All monetary amounts use `Decimal` rounded to 2 decimal places (`Decimal("0.01")`) via `ROUND_HALF_UP` (with `MONTHLY` Apr–Dec fallback to `ROUND_DOWN` only if needed to prevent negative January residue on sub-paisa edge cases).

---

## 5. Verification & Test Evidence

Executed `python -m pytest -v` (16/16 passed):

- `V01` (`test_v01_annual_vs_term_same_concession_basis`): Verified `ANNUAL` applies 3% discount (`1,440.00`) on post-concession `net_tuition` (`48,000.00`), while `TERM` does not (`66,560.00` vs `68,000.00`).
- `V02` (`test_v02_term_40_30_30_and_due_dates`): Verified `TERM` splits `40/30/30` across `2026-04-10`, `2026-08-10`, `2026-12-10` and reconciles exactly to `annual_total`.
- `V03` (`test_v03_monthly_not_divisible_by_10_january_absorbs_residue`): Verified `Apr–Dec` are equal and `Jan` absorbs exact rounding residue for both `tuition_due` and `other_heads_due`.
- `V04` (`test_v04_transport_joining_day_15_vs_day_16`): Verified Zone B joins on 15th (`2,400.00`) vs 16th (`1,200.00`).
- `V05` (`test_v05_hostel_shared_and_single_with_one_deposit_and_withdrawal`): Verified Shared (`9,000.00`), Single (`12,000.00`), one-time security deposit, and withdrawal refund less damages (`10,500.00`).
- `V06` (`test_v06_hostel_with_concession_remains_undiscounted`): Verified 75% combined concession leaves hostel monthly fee (`12,000.00`) and security deposit (`12,000.00`) completely undiscounted.
- `V07` (`test_v07_midyear_admission_day_15_vs_day_16_prorating`): Verified `2026-07-15` counts July (`9/12`) vs `2026-07-16` starts August (`8/12`), development fee is unprorated (`10,000.00`), and admission fee is fixed (`10,000.00`).
- `V08` (`test_v08_plan_change_before_vs_on_or_after_first_due_date`): Verified plan change succeeds on `2026-04-09` and raises `PlanChangeError` on `2026-04-10` and `2026-04-11`.
