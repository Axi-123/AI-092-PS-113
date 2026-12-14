# Week 3 Module Notes — Fees, Installments, Add-ons & Fee Revisions (PS-113)

- **Owner:** Aveepsa Hatua (Register No. 2462319, Section 6BTCSDS, Team AI-092)
- **Repository:** `https://github.com/Axi-123/AI-092-PS-113` (local standalone folder `c:\Users\Dell\Desktop\Week2`; no `.git` repository present locally)
- **Scope:** Week 3 Tasks 1–4 (`BR-01`, `BR-04`, `BR-05`, `BR-08`, `BR-11`, `BR-12`), mandatory edge cases (`E02`, `E06`, `E08`), and cross-module adjustment hooks (`E04` sibling rerank, `E07` refundable term tuition).

---

## 1. Week 3 Deliverables

- [src/fees.py](file:///c:/Users/Dell/Desktop/Week2/src/fees.py) — Task 1 & Task 3: fee-card CSV validation (duplicate grade, missing columns, negative heads), `BR-12` concession-then-plan precedence, and `BR-08` mid-year admissions with strict out-of-year bounds (`allow_prior_year_as_full=False` default) and `ACADEMIC_YEAR_12` / `BILLING_10` calendars.
- [src/installments.py](file:///c:/Users/Dell/Desktop/Week2/src/installments.py) — Task 1: `ANNUAL`, `TERM` (40/30/30 on `10 Apr`, `10 Aug`, `10 Dec`), and `MONTHLY` (10 equal installments `Apr–Jan`, January absorbs exact residue), plus `change_payment_plan` boundary enforcement (`as_of_date < first_due_date`).
- [src/addons.py](file:///c:/Users/Dell/Desktop/Week2/src/addons.py) — Task 2: effective-dated `AddOnEvent` lifecycle processing (`ACTIVATE`, `CHANGE_ROUTE`, `CHANGE_ROOM`, `REMOVE`) via `process_transport_events` and `process_hostel_events`, duplicate/overlap booking rejection, unauthorized retroactive change guardrails, one-time hostel security deposit tracking across room switches, and withdrawal settlement less damages.
- [src/fee_revisions.py](file:///c:/Users/Dell/Desktop/Week2/src/fee_revisions.py) — Task 4: `BR-11` `FeeRevisionEvent` + `apply_fee_revision` (<=10% future unpaid installments only; >10% requires `board_approved=True` and schedules `academic_year + 1`; duplicate `revision_id` and pre-paid protection), `apply_sibling_rerank_adjustment` (`BR-02` / `E04`), and `calculate_refundable_term_tuition` (`BR-09` / `E07`).
- [src/integration.py](file:///c:/Users/Dell/Desktop/Week2/src/integration.py) — Deterministic pipeline facade (`build_student_demand_bundle`) returning `StudentDemandBundle` for Axilia's downstream payment, late-fee, withdrawal, and reporting modules.
- [examples/demo_week3.py](file:///c:/Users/Dell/Desktop/Week2/examples/demo_week3.py) — Deterministic synthetic fixture demonstration covering dated add-on events, `BR-11` 5% revision, `E04` rerank, and `E07` 30-day term refund input.

---

## 2. Rule-to-Test Traceability Matrix

| Rule / Case | Test Function(s) | Verified Behavior |
|---|---|---|
| `BR-01` / `V01` | `test_v01_br01_annual_vs_term_same_concession_basis`, `test_br01_week3_task1_net_40000_other_10000_annual_vs_term` | 3% annual discount applied to post-concession `net_tuition` only (`40,000 -> 1,200` discount, `48,800` total); `TERM` has `0` discount |
| `BR-01` / `V02` | `test_v02_br01_term_40_30_30_and_due_dates`, `test_br01_week3_task1_net_40000_other_10000_term_20000_15000_15000` | `40/30/30` split (`20,000 / 15,000 / 15,000`) on `10 Apr`, `10 Aug`, `10 Dec` with covered month tuples |
| `BR-01` / `V03` / `E08` | `test_v03_e08_br01_monthly_not_divisible_by_10_january_absorbs_residue` | `Apr–Dec` strictly equal; `Jan` absorbs exact rounding residue for both tuition and other heads |
| `BR-01` / `V08` | `test_v08_br01_plan_change_before_vs_on_or_after_first_due_date` | Plan change allowed on `2026-04-09`, rejected on `2026-04-10` and `2026-04-11` |
| `BR-01` Validation | `test_br01_duplicate_card_csv_and_negative_head_rejected`, `test_br01_invalid_plan_rejected`, `test_load_fee_cards_csv_and_unknown_grade_error` | Missing grade, duplicate grade CSV, negative heads, and invalid plan fail clearly |
| `BR-03` / `BR-12` | `test_br03_ews_concession_applies_to_tuition_and_50pct_other_heads` | EWS 100% tuition + 50% on standard other heads (`StudentConcessionProfile` keys supported) |
| `BR-04` / `V04` / `E02` | `test_v04_e02_br04_transport_joining_day_15_vs_day_16` | Zone B join on 15th bills `2,400.00`; join on 16th bills `1,200.00` |
| `BR-04` Events | `test_br04_transport_route_change_and_removal_events`, `test_br04_duplicate_overlapping_and_retroactive_transport_rejected` | Dated `CHANGE_ROUTE`, `REMOVE`, duplicate/overlap rejection, and unauthorized retroactive block |
| `BR-05` / `V05` / `V06` | `test_v05_br05_hostel_shared_single_deposit_once_and_room_change`, `test_v06_br05_hostel_with_concession_remains_undiscounted` | Shared `9,000` / Single `12,000`, one-time deposit across room change, damages deduction, 0% concession on hostel |
| `BR-08` / `V07` / `E06` | `test_v07_e06_br08_midyear_admission_day_15_vs_day_16_prorating`, `test_br08_midyear_first_last_eligible_and_out_of_year_dates` | 15th includes month / 16th excludes month; development unprorated; fixed `10,000` admission fee; 4/10 example (`60,000 -> 24,000`); out-of-year rejected |
| `BR-11` | `test_br11_revision_zero_percent_and_ten_percent_future_only`, `test_br11_revision_above_ten_percent_requires_board_approval`, `test_br11_duplicate_revision_and_payment_before_revision_preserved` | `0%`, `10%` future-only (`due_date > effective_date`), `10.01%` blocked without `board_approved` / scheduled `academic_year + 1` with flag, duplicate & pre-paid preservation |
| `BR-02` / `E04` | `test_e04_br02_sibling_rerank_effective_next_installment_no_retroactive_change` | Eldest withdrawal reranks sibling from next future unpaid installment only |
| `BR-09` / `E07` | `test_e07_br09_refundable_term_tuition_30_vs_29_day_notice` | 30 days before term qualifies; 29 days fails; last term excluded; other heads non-refundable |
| Integration | `test_integration_bundle_deterministic_and_isolated_across_students` | Repeated runs identical; two students never share add-ons or deposits |

---

## 3. Decision Log (Week 3 Flagged / Isolated Decisions)

| Decision Topic | Source | Owner | Choice & Rationale | Test |
|---|---|---|---|---|
| Academic month denominator (`BR-08`) | `BR-08` / `week1-design.md` §8.3 | Aveepsa | Default `ProrationCalendar.BILLING_10` (`Apr–Jan`, 10 billing months) per `docs/week1-design.md` §8.3 and `docs/business-rules.md` `BR-08`; `ACADEMIC_YEAR_12` (`Apr–Mar`) also supported explicitly. | `test_v07_e06_br08_midyear_admission_day_15_vs_day_16_prorating`, `test_br08_midyear_first_last_eligible_and_out_of_year_dates` |
| Rounding precision & order (`BR-01`, `BR-08`, `BR-12`) | `BR-01` | Aveepsa | `Decimal("0.01")` (`ROUND_HALF_UP`); order: mid-year proration -> Ashwin concession -> 3% annual discount -> installment split (Jan/Term 3 absorbs residue). | `test_v03_e08_br01_monthly_not_divisible_by_10_january_absorbs_residue` |
| Same-day revision boundary & base (`BR-11`) | `BR-11` | Aveepsa | `inst.due_date > event.effective_date` AND `paid_amount == 0` AND `status == PENDING`; same-day due installments are treated as due and untouched. Base is scheduled installment `tuition_due` (+ `other_heads_due` under `RevisionTarget.TUITION_AND_OTHER`). | `test_br11_revision_zero_percent_and_ten_percent_future_only` |
| Add-on removal & route-change prorating (`BR-04`, `BR-05`) | `BR-04/05` | Aveepsa | `RemovalProrationPolicy.HALF_ON_OR_BEFORE_15` (symmetric with join rule; `FULL_MONTH_ON_ACTIVE` also supported); mid-month route/room change assigns the month to new route if day `<= 15`, else old route finishes month to prevent double-billing. | `test_br04_transport_route_change_and_removal_events` |
| Hostel room-change deposit (`BR-05`) | `BR-05` | Aveepsa | Deposit collected once (`security_deposit_due_now = 0` on `CHANGE_ROOM`); original held deposit carries forward unchanged (flagged for mentor confirmation whether an upgrade top-up is needed). | `test_v05_br05_hostel_shared_single_deposit_once_and_room_change` |
| Mid-month add-on installment placement | `BR-04/12` | Aveepsa | Default `AddOnAllocationPolicy.PERIOD_MATCH` attaches by `(billing_year, billing_month)`; `NEXT_DUE_OR_LAST` routes post-due activations to the next installment with `due_date >= effective_date`. | `test_attach_addons_to_schedule_and_midmonth_audit` |

---

## 4. Verification Results & Unresolved Blockers

- **Command executed:** `python -m pytest -q` (and `python -m pytest -v`)
- **Observed result:** **29 passed** across `tests/test_fees.py`, `tests/test_installments.py`, `tests/test_addons.py`, and `tests/test_fee_revisions.py`.
- **Demo run:** `python -m examples.demo_week3` produced deterministic output for `STU-W3-01` (`TRM-01: 36800.00`, `TRM-02: 34200.00`, `TRM-03: 29310.00`), `E04` rerank delta `INR 990.00`, and `E07` refundable tuition `INR 16200.00`.
- **Aligned Week 1 Docs:** Verified against [docs/business-rules.md](file:///c:/Users/Dell/Desktop/Week2/docs/business-rules.md), [docs/week1-design.md](file:///c:/Users/Dell/Desktop/Week2/docs/week1-design.md), and [docs/module-ownership.md](file:///c:/Users/Dell/Desktop/Week2/docs/module-ownership.md) (including 10-month `BILLING_10` mid-year denominator and `BR-03` EWS `other_heads_rate` support).
- **Unresolved Blockers (not present in this local folder):**
  1. Official sample dataset files from the assignment email thread (12 grades, 60 students in 8 sibling groups, 30 add-on events, 350 payments with 6 bounces, 35 expected ledgers) are not in `c:\Users\Dell\Desktop\Week2`, so official ledger comparison could not be run here. All CSV/test inputs in `data/`, `examples/`, and `tests/` are synthetic fixtures.
  2. Git repository (`.git`, PR #4) and teammate Python modules (`students.py`, `concessions.py`, `payments.py`, `late_fees.py`, `withdrawals.py`, `reports.py`) are not present in this local folder, so cross-repo commit hash and teammate runtime integration remain to be executed inside the cloned Git repository.
