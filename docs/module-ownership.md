# Module Ownership & Responsibilities (Team AI-092)

**Project:** PS-113 — School Fee Management Engine with Installments, Sibling Concessions, Late Fees and Add-ons  
**Team ID:** AI-092  
**Implementation Language:** Python 3.10+

---

## 1. Member Ownership Matrix

| Member | Primary Modules | Primary Business Rules | Core Responsibilities |
| :--- | :--- | :--- | :--- |
| **Ashwin Varghese**<br>`2462318` | • Student Enrollment<br>• Sibling Management<br>• Concession Engine | • BR-02 (Sibling Concessions)<br>• BR-03 (Category Concessions)<br>• BR-08 (Mid-Year Student Onboarding)<br>• BR-12 (Concession Precedence) | Student ingestion, sibling chronological ranking, dynamic re-ranking on withdrawal, category concessions, additive stacking, and 60% combined cap enforcement. |
| **Aveepsa Hatua**<br>`2462319` | • Fee Structure Master<br>• Installment Engine<br>• Add-on Services (Transport & Hostel)<br>• Fee Revision Engine | • BR-01 (Installment Plans)<br>• BR-04 (Transport Charges)<br>• BR-05 (Hostel Charges)<br>• BR-11 (Fee Revisions)<br>• BR-12 (Plan Discount & Split) | Grade-wise fee structure loading, Annual/Term/Monthly schedule generation, plan-locking rules, rounding residue absorption, transport route pro-rating, hostel room/deposit billing, and fee revision validation. |
| **Axilia Jennifer B**<br>`2462320` | • Payment Allocation<br>• Late Fee & Defaulters<br>• Cheque Dishonor Reversal<br>• Withdrawal & TC Clearance<br>• Reporting & CLI Engine | • BR-06 (Late Fees & Defaulters)<br>• BR-07 (Payment Allocation Order)<br>• BR-09 (Withdrawal & Refunds)<br>• BR-10 (Cheque Bounce)<br>• BR-12 (Late Fee Accrual) | Payment ingestion, waterfall allocation, advance credit rollover, Rs 50/day late fee accrual & Rs 1,500 cap, April 7-day grace period, defaulter flagging (>60 days), cheque bounce reversal, withdrawal refund computation, TC clearance, and ledger reporting. |

---

## 2. Detailed Ownership Breakdown

### 2.1 Ashwin Varghese (2462318): Enrollment, Sibling Relationships & Concessions
- **Assigned Modules:**
  - `student_enrollment`: Parses and validates student demographics, grade, section, admission date, and admission category.
  - `sibling_manager`: Maintains sibling groups, computes chronological birth/enrollment seniority, and implements dynamic re-ranking when elder siblings withdraw.
  - `concession_calculator`: Implements category concessions (Staff Ward 50%, Merit 25%, EWS 100% tuition + 50% other heads), single-highest category selection, additive stacking with sibling discounts, and the mandatory 60% combined tuition concession cap.
- **Relevant Business Rules:** BR-02, BR-03, BR-08 (onboarding portion), BR-12 (steps 1–3).
- **Testing Ownership:**
  - Unit tests for sibling rank evaluation (1st = 0%, 2nd = 10%, 3rd+ = 20%).
  - Edge case testing for eldest sibling withdrawal mid-year triggering re-ranking from the subsequent installment.
  - Verification of category selection precedence (Merit vs Staff Ward).
  - Validation of additive stacking and enforcement of the 60% combined cap (e.g., Staff Ward 50% + 3rd Sibling 20% capped at 60%).
- **Cross-Module Dependencies:**
  - *Provides:* Net discount percentages and concession amounts per fee head to Aveepsa's Installment Engine.
  - *Consumes:* Student withdrawal events from Axilia's Withdrawal Module to trigger sibling re-ranking.

---

### 2.2 Aveepsa Hatua (2462319): Fee Structures, Installment Plans & Add-ons
- **Assigned Modules:**
  - `fee_structure_master`: Ingests and stores grade-wise rates for tuition, development, lab, activity, and exam heads, plus flat admission fees.
  - `installment_engine`: Computes Annual (3% tuition discount), Term (40/30/30 on 10 Apr, 10 Aug, 10 Dec), and Monthly (10 equal installments Apr–Jan) schedules, enforcing plan change locks post-first-due-date and absorbing rounding residues into the 10th installment.
  - `addon_manager`: Manages Transport zone pricing (Zone A: Rs 1,800, Zone B: Rs 2,400, Zone C: Rs 3,000) with 15th-day pro-rating, and Hostel room rates (Shared: Rs 9,000, Single: Rs 12,000) with 1-month refundable security deposit.
  - `fee_revision`: Validates mid-year price adjustments ($\le 10\%$ for future installments; $> 10\%$ deferred to next academic year requiring `BOARD_APPROVED` flag).
- **Relevant Business Rules:** BR-01, BR-04, BR-05, BR-11, BR-12 (steps 4–6).
- **Testing Ownership:**
  - Term split percentage verification (40%, 30%, 30%) and due date assignment.
  - Monthly installment equality and rounding residue absorption in January.
  - Transport pro-rating boundary tests (opt-in on 15th = 100% vs 16th = 50%).
  - Non-discountability validation for hostel charges and security deposits.
  - Plan switching restriction enforcement on or after the first due date.
- **Cross-Module Dependencies:**
  - *Consumes:* Concession percentages from Ashwin's Concession Module to compute net base tuition.
  - *Provides:* Scheduled installment demands, due dates, and fee head breakdowns to Axilia's Payment & Ledger Module.

---

### 2.3 Axilia Jennifer B (2462320): Payments, Penalties, Withdrawals & Reporting
- **Assigned Modules:**
  - `payment_allocator`: Ingests payments and applies the BR-07 waterfall hierarchy (Late fees $\rightarrow$ Tuition $\rightarrow$ Other heads $\rightarrow$ Add-ons $\rightarrow$ Next installment), managing overpayment as advance credit.
  - `late_fee_engine`: Tracks overdue days, applies the 7-day April grace period, accrues Rs 50/day late fee up to Rs 1,500/installment, flags Defaulters (>60 days), and toggles exam hall ticket status to `WITHHELD`.
  - `cheque_bounce_handler`: Executes transaction reversal, debits Rs 500 penalty, and triggers retroactive late fee recomputation from the original due date.
  - `withdrawal_settlement`: Evaluates 30-day advance notice for full unstarted terms, enforces zero refund for last-term withdrawals, computes deposit refunds minus damages, and guards TC issuance until dues are zero.
  - `reporting_cli`: Executes CLI commands and formats outputs (Fee Demand, Account Ledger, Defaulter List).
- **Relevant Business Rules:** BR-06, BR-07, BR-09, BR-10, BR-12 (step 7).
- **Testing Ownership:**
  - Strict waterfall allocation sequence verification under partial payments.
  - Advance credit retention and rollover across upcoming installments.
  - April 7th-day grace boundary (day 7 = Rs 0 late fee; day 8 = penalty accrual).
  - Day 61 defaulter flag and hall ticket withholding assertion.
  - Cheque bounce reversal and retroactive late fee recalculation.
  - Withdrawal refund eligibility with exact 30-day notice vs 29-day notice.
- **Cross-Module Dependencies:**
  - *Consumes:* Installment schedules, due dates, and itemized demands from Aveepsa's Installment Engine.
  - *Provides:* Withdrawal notifications to Ashwin's Sibling Module for sibling re-ranking; account balance updates to the central ledger.

---

## 3. Integration & Testing Contracts

1. **Contract 1 (Ashwin $\rightarrow$ Aveepsa):** Ashwin's module provides `StudentConcessionProfile(student_id, tuition_discount_pct, other_heads_discount_pct)` which Aveepsa's module consumes before generating installment amounts.
2. **Contract 2 (Aveepsa $\rightarrow$ Axilia):** Aveepsa's module publishes `InstallmentSchedule(schedule_id, list[InstallmentDemand])` with itemized heads, due dates, and grace end dates for Axilia's waterfall engine.
3. **Contract 3 (Axilia $\rightarrow$ Ashwin):** When Axilia's module processes a `StudentWithdrawalEvent`, it immediately invokes `SiblingManager.re_rank_group(group_id, effective_installment_date)` in Ashwin's module.
