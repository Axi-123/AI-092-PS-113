# Business Rules Specification (PS-113)

This document formalizes all 12 business rules for the School Fee Management Engine (PS-113) as specified in the assignment brief.

---

## BR-01: Installment Plans

- **Description:** Governs the available payment schedules (ANNUAL, TERM, MONTHLY), tuition plan discounts, rounding absorption, and the deadline for modifying payment plans.
- **Conditions & Exact Calculation Logic:**
  - **ANNUAL Plan:** Single payment covering the full academic year. Grants a flat **3% discount** computed strictly on net tuition (after all applicable concessions).
    $$\text{Discounted Tuition} = \text{Net Tuition} \times (1 - 0.03)$$
    $$\text{Total Annual Demand} = \text{Discounted Tuition} + \text{Other Heads} + \text{Add-ons}$$
  - **TERM Plan:** 3 installments distributed on fixed calendar dates:
    - Installment 1: **40%** due on **10 April**
    - Installment 2: **30%** due on **10 August**
    - Installment 3: **30%** due on **10 December**
  - **MONTHLY Plan:** 10 equal installments spanning April through January (10 months).
    - Base monthly installment: $\lfloor \text{Total Annual Fee} / 10 \rfloor$
    - Any fractional rounding residue is accumulated and absorbed entirely into the 10th installment (**January**).
  - **Plan Switching:** A student/parent may change their installment plan **only before the first due date** (i.e., before 10 April). Plan switching is strictly prohibited once the first due date has passed.
- **Expected Output:** An itemized installment schedule with due dates, head-wise breakdowns, and exact payable amounts.
- **Associated Edge Cases:**
  - Monthly plan rounding residue on the January installment.
  - Attempting to switch plans on or after 10 April (must be rejected).
  - *Clarification Required:* Calendar due date for the Annual plan (assumed 10 April matching Term 1).
  - *Clarification Required:* Exact monthly due day for Monthly plan (assumed 10th of each month, Apr–Jan).
- **Test Scenario:**
  - *Input:* Annual Net Tuition = Rs 1,00,003, Other heads = Rs 0, Plan = MONTHLY.
  - *Expected Result:* Installments 1 through 9 (Apr–Dec) = Rs 10,000 each; Installment 10 (Jan) = Rs 10,003 (absorbing the Rs 3 rounding residue).

---

## BR-02: Sibling Concessions

- **Description:** Establishes progressive tuition fee concessions for families with multiple siblings concurrently enrolled in the institution.
- **Conditions & Exact Calculation Logic:**
  - Eligibility requires active concurrent enrollment and verified sibling linkage.
  - Ranking is determined by chronological age / admission date order:
    - **1st Child (Eldest enrolled):** 0% concession (pays full tuition).
    - **2nd Child:** **10% concession** on tuition fee only.
    - **3rd Child and beyond:** **20% concession** on tuition fee only.
  - Concessions apply exclusively to the **Tuition Fee** head (never to development, lab, activity, exam, or add-ons).
  - **Re-ranking on Withdrawal:** If the eldest sibling withdraws from the school mid-year, the remaining active siblings re-rank effective from the **next installment**:
    - The 2nd child becomes the eldest (pays full tuition from the next installment).
    - The 3rd child becomes the 2nd child (moves from 20% to 10% concession from the next installment).
- **Expected Output:** Sibling discount percentage applied to tuition and adjusted installment schedules.
- **Associated Edge Cases:**
  - Eldest sibling withdrawing mid-term triggering re-ranking for future installments while past installments remain unchanged.
  - *Clarification Required:* Tie-breaker rule for twins or multiple siblings admitted on the same date.
- **Test Scenario:**
  - *Input:* 3 siblings enrolled with Annual Tuition of Rs 60,000 each on TERM plan (40/30/30). Eldest withdraws after Term 1.
  - *Expected Result:*
    - Term 1: Child 1 pays Rs 24,000 (100%); Child 2 pays Rs 21,600 (90%); Child 3 pays Rs 19,200 (80%).
    - Terms 2 & 3: Child 2 is now eldest, pays Rs 18,000 per term (100%); Child 3 is now 2nd child, pays Rs 16,200 per term (90%).

---

## BR-03: Category Concessions

- **Description:** Defines fee waivers for specific categories (Staff Ward, Merit, EWS) and rules for stacking with sibling concessions.
- **Conditions & Exact Calculation Logic:**
  - **Staff Ward:** **50% concession** on tuition fee.
  - **Merit:** **25% concession** on tuition fee (requires qualifying previous academic year score $\ge 90\%$).
  - **EWS (Economically Weaker Section):** **100% concession** on tuition fee AND **50% concession** on all other standard heads (development, lab, activity, exam).
  - **Category Precedence:** Only the single highest category concession applies if a student qualifies for multiple categories.
  - **Sibling Stacking & Combined Cap:** Sibling concession stacks additively with any one category concession, subject to a hard **combined cap of 60% on tuition**:
    $$\text{Tuition Concession \%} = \min(\text{Category \%} + \text{Sibling \%}, 60\%)$$
    *(Note: EWS provides 100% standalone tuition waiver by statutory definition; stacking cap applies to combinable percentages).*
- **Expected Output:** Net concession percentages per fee head and adjusted payable base.
- **Associated Edge Cases:**
  - Staff Ward (50%) who is also a 3rd sibling (20%): $50\% + 20\% = 70\%$, capped at **60%** on tuition.
  - Merit student (25%) who is also a 2nd sibling (10%): $25\% + 10\% = 35\%$ on tuition (within 60% cap).
  - Student qualifying for both Merit (25%) and Staff Ward (50%): highest category applied (50%).
- **Test Scenario:**
  - *Input:* Annual Tuition = Rs 1,00,000. Student is Staff Ward (50%) and 3rd sibling (20%).
  - *Expected Result:* Additive concession = 70%, capped at 60%. Concession amount = Rs 60,000. Net Tuition Payable = Rs 40,000.

---

## BR-04: Transport Charges

- **Description:** Manages route-based recurring monthly transport fees, mid-month pro-rating, and installment billing synchronization.
- **Conditions & Exact Calculation Logic:**
  - Flat monthly fee determined by zone rate card:
    - **Zone A:** Rs 1,800 / month
    - **Zone B:** Rs 2,400 / month
    - **Zone C:** Rs 3,000 / month
  - Billed alongside each installment covering the specific months of that installment block.
  - **Mid-Month Opt-in Pro-rating:**
    - Joined on or before the **15th of the month**: bills the **full month** fee.
    - Joined after the 15th (**16th onwards**): bills **half month (50%)** fee.
  - Transport fees are add-ons and are **never discounted** by category or sibling concessions.
- **Expected Output:** Transport charge line item added to the installment fee demand.
- **Associated Edge Cases:**
  - Transport opted on exactly the 15th (billed 100% of the month).
  - Transport opted on the 16th (billed 50% of the month).
  - *Clarification Required:* Cancellation/de-registration policy and refundability during an active term.
- **Test Scenario:**
  - *Input:* Student joins Zone B (Rs 2,400/month) on July 15th.
  - *Expected Result:* Billed full month charge for July = Rs 2,400 (joined $\le$ 15th).

---

## BR-05: Hostel Charges

- **Description:** Regulates monthly boarding and lodging fees, room categories, security deposits, and non-discountability.
- **Conditions & Exact Calculation Logic:**
  - Monthly room rate (inclusive of mess):
    - **Shared Room:** Rs 9,000 / month
    - **Single Room:** Rs 12,000 / month
  - **Security Deposit:** Exactly **1 month of the applicable room fee** collected once at the time of hostel admission.
  - **Refund of Security Deposit:** Refundable upon student withdrawal, strictly minus deductions for verified damages.
  - **No Concessions:** Hostel charges and security deposits are **never discounted** by any concession.
- **Expected Output:** Monthly hostel fee and one-time security deposit line item.
- **Associated Edge Cases:**
  - EWS or Staff Ward student opting for single room hostel (pays full Rs 12,000/month + Rs 12,000 deposit; 0% concession).
  - Assessed damage exceeding security deposit at withdrawal (*Clarification Required:* recovery via academic clearance withholding).
- **Test Scenario:**
  - *Input:* Student enrolls in Shared Hostel (Rs 9,000/month) with 100% EWS category waiver.
  - *Expected Result:* Billed Rs 9,000 first month fee + Rs 9,000 security deposit = Rs 18,000. Concession applied = Rs 0.

---

## BR-06: Late Fees and Defaulters

- **Description:** Computes daily overdue penalties, enforces the April grace period, caps late fees, and triggers defaulter/withholding flags.
- **Conditions & Exact Calculation Logic:**
  - **Daily Late Fee:** **Rs 50 per day**, accruing starting the day immediately following the due date.
  - **Late Fee Cap:** Capped at a maximum of **Rs 1,500 per installment** (reached on the 30th overdue day).
  - **April Grace Period:** A **7-day grace period** applies strictly to the April installment (due 10 April):
    - Payments made on or before 17 April incur Rs 0 late fee.
    - If unpaid by 17 April, late fees accrue starting from the 8th day post-due-date (18 April).
  - **Defaulter & Withholding Threshold:** If any installment remains unpaid for **more than 60 days** past its due date:
    - Student is flagged as **DEFAULTER**.
    - Exam hall ticket status is set to **WITHHELD**.
- **Expected Output:** Calculated late fee amount, defaulter status flag, and exam hall ticket status (`ACTIVE` vs `WITHHELD`).
- **Associated Edge Cases:**
  - Payment on the 7th day of grace for April (17 April) -> Late fee = Rs 0.
  - Payment on the 8th day after April due date (18 April) -> Late fee begins.
  - Unpaid installment reaching day 61 -> Flagged as DEFAULTER, hall ticket WITHHELD, late fee remains capped at Rs 1,500.
- **Test Scenario:**
  - *Input:* Term 2 installment (due 10 August) paid on 30 September (51 days overdue).
  - *Expected Result:* Uncapped late fee = $51 \times 50 = \text{Rs } 2,550$. Capped late fee = Rs 1,500. Days overdue $\le 60$, so Defaulter = False, Hall Ticket = ACTIVE.

---

## BR-07: Payment Allocation

- **Description:** Defines the strict waterfall sequence for allocating partial or lump-sum payments across heads and advance credit handling.
- **Conditions & Exact Calculation Logic:**
  - Payments are applied in the following strict waterfall hierarchy:
    1. **Late Fees** (oldest overdue installment to newest).
    2. **Oldest Installment Tuition Fee**.
    3. **Oldest Installment Other Heads** (development, lab, activity, exam).
    4. **Oldest Installment Add-ons** (transport, hostel).
    5. **Next Installment** (repeating steps 2 $\rightarrow$ 3 $\rightarrow$ 4 for subsequent dues).
  - **Overpayment:** Any surplus payment remaining after clearing all currently matured demands is recorded as an **Advance Credit** and applied automatically to the next installment.
- **Expected Output:** Itemized allocation receipt, updated balance per fee head, and advance credit ledger balance.
- **Associated Edge Cases:**
  - Partial payment covering only late fees and partial tuition.
  - Overpayment exceeding the entire year's fee obligation held as unallocated credit.
- **Test Scenario:**
  - *Input:* Due: Late fee = Rs 500, Tuition = Rs 10,000, Other heads = Rs 3,000, Transport = Rs 2,000. Payment received = Rs 11,000.
  - *Expected Result:* Late fee cleared (Rs 500); Tuition cleared (Rs 10,000); Other heads partially cleared with remaining Rs 500 (Rs 2,500 remaining due); Transport remains Rs 2,000 due.

---

## BR-08: Mid-Year Admission

- **Description:** Governs pro-ration of tuition and recurring heads, non-pro-rated charges, and cut-off day rules for mid-year entrants.
- **Conditions & Exact Calculation Logic:**
  - **Admission Fee:** **Rs 10,000 flat**, collected once upon admission; **never pro-rated**.
  - **Development Fee:** **Never pro-rated**; payable in full regardless of admission date.
  - **Tuition and Other Heads (Lab, Activity, Exam):** Pro-rated based on the count of remaining active months in the academic year:
    - Admitted on or before the **15th of the month**: That month **counts** in full in remaining months.
    - Admitted on or after the **16th of the month**: That month is **excluded** from remaining months.
    $$\text{Pro-rated Fee} = \frac{\text{Remaining Months}}{\text{Total Academic Months}} \times \text{Annual Head Fee}$$
- **Expected Output:** Customized mid-year fee structure with flat fees and pro-rated head amounts.
- **Associated Edge Cases:**
  - Admission on the 15th of the month (month included in pro-rata).
  - Admission on the 16th of the month (month excluded from pro-rata).
  - *Clarification Required:* Total academic months in the base denominator (10 vs 12 months; standard academic fee schedule uses 10 months Apr–Jan).
- **Test Scenario:**
  - *Input:* Student admitted on 16 August. Annual Tuition = Rs 60,000; Annual Development = Rs 15,000; Admission Fee = Rs 10,000. (10-month academic base: Apr–Jan).
  - *Expected Result:* August excluded (admitted $\ge$ 16th). Remaining months = 5 (Sept, Oct, Nov, Dec, Jan). Pro-rated Tuition = $(5/10) \times 60,000 = \text{Rs } 30,000$. Development Fee = Rs 15,000 (full). Admission Fee = Rs 10,000 (flat). Total = Rs 55,000.

---

## BR-09: Withdrawal and Refunds

- **Description:** Dictates refund eligibility, notice period criteria, non-refundable components, and clearance requirements for Transfer Certificates (TC).
- **Conditions & Exact Calculation Logic:**
  - **Tuition Refund Eligibility:** Tuition is refundable **only for full unstarted terms**, provided formal written withdrawal notice is submitted at least **30 days prior** to the start date of the unstarted term.
  - **Non-Refundable Heads:** All non-tuition heads (Admission, Development, Lab, Activity, Exam, and utilized add-on charges) are strictly **non-refundable**.
  - **Last Term Restriction:** A withdrawal occurring in the **last term** of the academic year refunds **nothing** (Rs 0).
  - **Transfer Certificate (TC) Issuance:** The TC is released **only when all outstanding dues are zero**.
  - **Hostel Deposit Refund:** Security deposit is refunded upon clearance minus verified damages.
- **Expected Output:** Refund amount, outstanding recovery statement, and TC issuance authorization status (`ISSUED` vs `BLOCKED`).
- **Associated Edge Cases:**
  - Notice submitted exactly 30 days before term commencement (eligible for refund).
  - Notice submitted 29 days before term commencement (ineligible; 0 refund).
  - Withdrawal initiated with pending late fees (TC blocked until late fees paid).
- **Test Scenario:**
  - *Input:* Annual fee paid upfront under TERM plan. Term 2 begins 10 August. Student submits withdrawal notice on 10 July (31 days prior). Term 2 (30%) and Term 3 (30%) are unstarted.
  - *Expected Result:* Notice $\ge$ 30 days. Tuition refund = $30\% + 30\% = 60\%$ of net tuition paid. Non-tuition fees = Rs 0 refunded. TC issued once clearance completed.

---

## BR-10: Cheque Bounce

- **Description:** Imposes penal charges, executes retroactive ledger reversal, and recomputes late fees upon payment dishonor.
- **Conditions & Exact Calculation Logic:**
  - **Dishonor Penalty:** Flat bounce charge of **Rs 500** debited to the student account.
  - **Payment Reversal:** Dishonored payment is reversed effective as of the original transaction date.
  - **Retroactive Late Fee Recomputation:** Late fees are recomputed as if the bounced payment had never occurred, accruing from the day after the original installment due date up to the current date (subject to the Rs 1,500 cap per installment).
- **Expected Output:** Reversal transaction entry, Rs 500 penalty charge, recomputed late fee debit, and updated total balance due.
- **Associated Edge Cases:**
  - Bounced cheque for an installment already past the late-fee cap (late fee remains capped at Rs 1,500 + Rs 500 bounce fee).
- **Test Scenario:**
  - *Input:* Cheque of Rs 15,000 presented on 10 August for Term 2 installment. Bounces on 25 August.
  - *Expected Result:* Rs 15,000 credit reversed. Rs 500 bounce charge debited. Late fee computed from 11 August to 25 August (15 days overdue $\times \text{Rs } 50 = \text{Rs } 750$). Total overdue demand = Rs 15,000 + Rs 500 + Rs 750 = Rs 16,250.

---

## BR-11: Fee Revisions

- **Description:** Controls mid-year and annual structural fee increases, approval thresholds, and applicability to pending installments.
- **Conditions & Exact Calculation Logic:**
  - **Revision $\le$ 10%:** Mid-year fee revision up to 10% applies **only to installments not yet due**. Already matured or settled installments remain unaffected.
  - **Revision > 10%:** Any revision exceeding 10% strictly requires a **`BOARD_APPROVED`** configuration flag and **cannot take effect mid-year**; it takes effect exclusively from the **next academic year**.
- **Expected Output:** Adjusted installment demands for future cycles or validation failure / deferral log.
- **Associated Edge Cases:**
  - Mid-year fee increase of exactly 10% without board flag (accepted for future installments).
  - Mid-year fee increase of 12% without board flag (rejected).
  - Mid-year fee increase of 12% with `BOARD_APPROVED` flag (scheduled for next academic year).
- **Test Scenario:**
  - *Input:* 8% tuition hike implemented on 15 July. Term 1 (due 10 Apr) already passed; Terms 2 (10 Aug) and 3 (10 Dec) pending.
  - *Expected Result:* Term 1 fee unchanged. Term 2 and Term 3 tuition amounts increased by 8%.

---

## BR-12: Calculation Precedence

- **Description:** Dictates the strict, non-negotiable pipeline order for computing concessions, discounts, splits, add-ons, and penalties.
- **Conditions & Exact Calculation Logic:**
  - All calculations must follow this exact sequential execution waterfall:
    1. **Category Concession (Highest):** Apply the single highest qualifying category concession to base tuition (Staff Ward 50%, Merit 25%, EWS 100%).
    2. **Sibling Concession Stacking:** Add the applicable sibling concession (10% for 2nd child, 20% for 3rd+) additively to the category concession.
    3. **Combined Cap Enforcement:** Cap the combined tuition concession at **60%** (unless EWS 100% statutory waiver applies). Compute Net Tuition.
    4. **Plan Discount:** If ANNUAL plan is selected, apply **3% discount** on Net Tuition.
    5. **Installment Split:** Divide net annual fees (tuition + other heads) across installments according to the plan rules (ANNUAL 100%, TERM 40/30/30, MONTHLY 10 equal splits with January absorbing residue).
    6. **Add-ons:** Add pro-rated monthly Transport charges (BR-04) and Hostel charges + Security Deposit (BR-05) to respective installment billing periods.
    7. **Late Fees:** Accrue daily late fees (BR-06) on overdue balances after due date / grace period expiry.
- **Expected Output:** Deterministic, fully reconciled student fee ledger and demand schedule.
- **Associated Edge Cases:**
  - Staff Ward (50%) + 3rd sibling (20%) + Annual Plan (3% discount): $50\% + 20\% = 70\% \rightarrow \text{capped at } 60\%$. Remaining 40% tuition receives 3% discount: $\text{Payable Tuition} = \text{Base} \times 0.40 \times (1 - 0.03) = 0.388 \times \text{Base}$.
- **Test Scenario:**
  - *Input:* Base Tuition = Rs 1,00,000, Other Heads = Rs 20,000. Student is Staff Ward (50%) and 2nd child (10%). Annual plan selected.
  - *Expected Result:*
    1. Category: 50%.
    2. Sibling: +10% $\rightarrow$ Total: 60%.
    3. Cap: 60% (valid, $\le 60\%$). Net Tuition = Rs 40,000.
    4. Plan Discount: $3\% \times \text{Rs } 40,000 = \text{Rs } 1,200 \rightarrow \text{Discounted Tuition} = \text{Rs } 38,800$.
    5. Total Annual Demand = Rs 38,800 + Rs 20,000 = Rs 58,800.
