# Domain Glossary: School Fee Management Engine (PS-113)

This glossary defines core domain entities, financial terms, status values, and business concepts utilized across the PS-113 engine specifications.

---

## 1. Core Academic & Student Entities

- **Student:** An enrolled pupil identified by a unique student ID, enrolled in a specific Grade and Section, with recorded admission date, sibling associations, and optional concession categories.
- **Grade:** The academic level (e.g., Nursery–Grade 12) determining the baseline fee structure.
- **Section:** Sub-division within a Grade (e.g., Grade 6 Section A).
- **Academic Year:** The annual operational school cycle, structured into 10 active academic billing months (April through January).
- **Sibling Group:** A cluster of students linked by verified parentage/guardianship within the institution, evaluated for sibling concession tiering.
- **Transfer Certificate (TC):** Formal official document issued upon withdrawal confirming departure and good standing; issued strictly when student dues are zero.

---

## 2. Fee Structure & Fee Heads

- **Fee Structure:** Grade-specific baseline schedule defining annual rates across standardized heads.
- **Fee Head:** An individual ledger category for itemized billing:
  - **Tuition Fee:** Core pedagogical instruction charge; the only head eligible for sibling concessions, category concessions (except EWS), and the Annual payment discount.
  - **Development Fee:** Annual campus infrastructure charge; non-refundable and never pro-rated upon mid-year admission.
  - **Lab Fee:** Laboratory and science facility charge; pro-ratable on mid-year admission, non-refundable on withdrawal.
  - **Activity Fee:** Co-curricular and sports charge; pro-ratable on mid-year admission, non-refundable on withdrawal.
  - **Exam Fee:** Assessment and examination administration charge; pro-ratable on mid-year admission, non-refundable on withdrawal.
  - **Admission Fee:** Flat, one-time Rs 10,000 non-refundable charge applied to new and mid-year admissions; never pro-rated.

---

## 3. Add-on Services

- **Add-on:** Optional auxiliary recurring service subscribed to by students, billed alongside installments.
- **Transport Charge:** Route-based monthly bus transit service:
  - **Zone A:** Rs 1,800 / month
  - **Zone B:** Rs 2,400 / month
  - **Zone C:** Rs 3,000 / month
  - *Pro-rating:* Joined on or before 15th = full month fee; joined 16th onwards = 50% month fee.
- **Hostel Charge:** Monthly residential boarding and lodging fee, inclusive of mess facilities:
  - **Shared Room:** Rs 9,000 / month
  - **Single Room:** Rs 12,000 / month
  - *Non-discountable:* Add-on fees are exempt from all concessions.
- **Security Deposit:** A refundable deposit equivalent to exactly 1 month of the assigned hostel room rate, collected once upon hostel enrollment and refunded upon withdrawal minus assessed property damages.

---

## 4. Installments & Payment Plans

- **Installment Plan:** The payment frequency selected by the parent/student before the first due date:
  - **ANNUAL Plan:** Single upfront payment granting a 3% discount on net tuition.
  - **TERM Plan:** 3 scheduled payments (Term 1: 40% on 10 April; Term 2: 30% on 10 August; Term 3: 30% on 10 December).
  - **MONTHLY Plan:** 10 equal installments spanning April through January; the 10th installment (January) absorbs any fractional rounding residue.
- **Due Date:** Calendar cut-off date by which an installment must be settled to avoid penal charges.
- **Grace Period:** A 7-day exemption window applied exclusively to the April installment (up to 17 April) during which no late fees accrue.
- **Plan Switching:** Modifying the installment plan; permissible strictly before the first installment due date (10 April).

---

## 5. Concessions & Waivers

- **Concession:** A percentage reduction applied to eligible fee heads prior to installment distribution.
- **Sibling Concession:** Progressive discount applied to tuition based on chronological enrollment order:
  - 1st (eldest) enrolled child: 0% (pays full).
  - 2nd child: 10% on tuition.
  - 3rd and subsequent children: 20% on tuition.
- **Sibling Re-ranking:** Dynamic re-calculation of sibling discount tiers effective from the next upcoming installment if the eldest sibling withdraws.
- **Category Concession:** Status-based institutional fee reductions:
  - **Staff Ward:** 50% waiver on tuition fee.
  - **Merit:** 25% waiver on tuition fee (requires previous academic year score $\ge 90\%$).
  - **EWS (Economically Weaker Section):** 100% waiver on tuition fee and 50% waiver across all other standard heads.
- **Concession Precedence & Stacking:** Only the highest single category concession applies. Sibling concession stacks additively with any one category concession.
- **Combined Concession Cap:** Hard limit of 60% on total tuition concession when stacking category and sibling discounts.

---

## 6. Financial Settlement, Penalties & Defaulters

- **Payment Allocation Waterfall:** Strict settlement priority for incoming payments:
  1. Outstanding Late Fees $\rightarrow$ 2. Oldest Installment Tuition $\rightarrow$ 3. Oldest Installment Other Heads $\rightarrow$ 4. Oldest Installment Add-ons $\rightarrow$ 5. Next Installment Dues.
- **Advance Credit (Overpayment):** Surplus funds received beyond current matured liabilities, retained in the ledger to offset subsequent installments.
- **Late Fee:** Penal surcharge of Rs 50/day assessed on overdue installments post-due-date / grace period, capped at Rs 1,500 per installment.
- **Defaulter:** A student whose installment dues remain unpaid for more than 60 days past the due date.
- **Hall Ticket Withholding:** Administrative disciplinary flag (`WITHHELD`) applied to exam admit cards for students flagged as Defaulters.
- **Cheque Bounce (Dishonor):** Transaction failure incurring a flat Rs 500 penalty, immediate reversal of credited amounts as of the original presentation date, and retroactive late fee recomputation.
- **Fee Revision:** Structural price adjustments: $\le 10\%$ applies mid-year only to future un-matured installments; $> 10\%$ requires a `BOARD_APPROVED` flag and takes effect only in the subsequent academic year.

---

## 7. Clarifications & System Boundaries

- *Clarification Required:* Specific calendar day for monthly plan due dates (assumed 10th of each month).
- *Clarification Required:* Academic base month count for mid-year admission pro-ration denominator (10 months Apr–Jan vs 12 calendar months).
- *Clarification Required:* Protocol for handling damage deductions exceeding the 1-month hostel security deposit.
