# Week 1 System Design Document: School Fee Management Engine

**Project:** PS-113 — School Fee Management Engine with Installments, Sibling Concessions, Late Fees and Add-ons  
**Team ID:** AI-092  
**Team Members:** Axilia Jennifer B (2462320), Aveepsa Hatua (2462319), Ashwin Varghese (2462318)  
**Implementation Stack:** Python 3.10+ (Standard Library, Dataclasses, Enum, Decimal, Pytest)  
**Interface:** Command-file driven CLI engine (No GUI)

---

## 1. System Scope & Objectives

### 1.1 Problem Statement
The PS-113 Fee Management Engine automates K-12 school fee computation across standard fee heads, resolves multi-tier concession stacking with hard caps, generates installment schedules (Annual, Term, Monthly), incorporates route/room add-ons with pro-rating, executes a strict payment allocation waterfall, tracks late penalties and defaulter lists, and manages mid-year events (admissions, withdrawals, cheque dishonor).

### 1.2 Core Functional Capabilities
1. **Fee Master Ingestion:** Ingest grade-wise fee heads (Tuition, Development, Lab, Activity, Exam) and add-on rate cards.
2. **Student Onboarding:** Record demographics, grade, section, admission date, sibling linkages, and concession categories.
3. **Installment Generation:** Calculate annual net demands and produce scheduled installment breakdowns with rounding absorption.
4. **Add-on Services Management:** Dynamically attach or terminate Transport and Hostel services with mid-month pro-rating.
5. **Waterfall Settlement:** Ingest payments, allocate strictly by priority (Late Fees $\rightarrow$ Tuition $\rightarrow$ Other Heads $\rightarrow$ Add-ons $\rightarrow$ Next Installment), and maintain advance credits.
6. **Penalties & Discipline:** Compute daily late fees, apply April grace periods, cap penalties, flag defaulters (>60 days), and withhold exam hall tickets.
7. **Lifecycle Events:** Handle mid-year admissions with cutoff pro-rating, withdrawal notice validation, refund calculations, TC clearance, and cheque bounce reversals.
8. **Reporting & CLI:** Produce itemized Fee Demands, Student Account Ledgers, and Defaulter Lists for arbitrary evaluation dates.

---

## 2. Architecture & Pipeline Design

### 2.1 Layered Architecture Overview
The engine follows a modular, decoupled domain design adhering to Single Responsibility and explicit interface contracts:

```
[ Input Layer: Command Files / CSV Ingestion ]
                    │
                    ▼
[ Core Domain Layer: Entities, Value Objects & Aggregates ]
  ├── Student & Sibling Hierarchy (Ashwin)
  ├── Fee Structures, Installments & Add-ons (Aveepsa)
  └── Payments, Penalties & Ledger Accounts (Axilia)
                    │
                    ▼
[ Calculation & Business Rule Pipelines ]
  ├── Concession & Stacking Pipeline (BR-02, BR-03, BR-12)
  ├── Schedule Generation Pipeline (BR-01, BR-04, BR-05, BR-11)
  └── Payment Waterfall & Reversal Pipeline (BR-06, BR-07, BR-09, BR-10)
                    │
                    ▼
[ Output Layer: Ledgers, Demand Receipts, Defaulter Reports ]
```

### 2.2 Calculation Precedence Waterfall (BR-12)
All financial evaluations execute deterministically in this sequential order:
1. **Category Concession:** Evaluate highest qualifying single category (Staff Ward 50%, Merit 25%, EWS 100%).
2. **Sibling Stacking:** Add 10% (2nd child) or 20% (3rd+ child) additively to the category concession.
3. **Combined Cap:** Enforce 60% hard cap on combined tuition concession (EWS statutory 100% applies standalone). Compute Net Tuition.
4. **Plan Discount:** Apply 3% discount on Net Tuition if the Annual plan is chosen.
5. **Installment Split:** Divide net annual fees into scheduled installments (Annual 100%, Term 40/30/30, Monthly equal 10-way with January absorbing residue).
6. **Add-ons Attachment:** Append pro-rated monthly Transport and Hostel charges (plus one-time security deposit) to active installments.
7. **Late Fee Assessment:** On any assessment date post due date / grace period, accrue Rs 50/day up to Rs 1,500/installment.

---

## 3. Domain Model & UML Diagrams

### 3.1 Class Diagram
The core entities, relationships, attributes, and multiplicities are modeled below:

```mermaid
classDiagram
    direction TB

    class Student {
        +String studentId
        +String name
        +String grade
        +String section
        +Date admissionDate
        +String siblingGroupId
        +CategoryConcession categoryConcession
        +StudentStatus status
        +HallTicketStatus hallTicketStatus
        +Date withdrawalDate
        +getSiblingRank() int
    }

    class SiblingGroup {
        +String groupId
        +List~String~ studentIds
        +reRankSiblings() void
        +getActiveSiblingCount() int
    }

    class FeeStructure {
        +String grade
        +int academicYear
        +Decimal tuitionFee
        +Decimal developmentFee
        +Decimal labFee
        +Decimal activityFee
        +Decimal examFee
        +Decimal admissionFee
    }

    class InstallmentSchedule {
        +String scheduleId
        +String studentId
        +InstallmentPlan planType
        +Decimal totalAnnualFee
        +Decimal netTuition
        +Decimal planDiscountAmount
        +boolean isLocked
        +generateSchedule() void
    }

    class Installment {
        +String installmentId
        +int installmentNumber
        +Date dueDate
        +Date gracePeriodEnd
        +Decimal tuitionDue
        +Decimal otherHeadsDue
        +Decimal addOnsDue
        +Decimal lateFeeAccrued
        +Decimal amountPaid
        +InstallmentStatus status
        +getRemainingBalance() Decimal
        +computeLateFee(Date asOfDate) Decimal
    }

    class AddOnBooking {
        +String bookingId
        +String studentId
        +AddOnType type
        +Date startDate
        +Date endDate
        +Decimal monthlyRate
        +boolean isActive
    }

    class TransportAddOn {
        +TransportZone zone
        +Decimal monthlyFee
        +boolean joinedMidMonth
        +isFullMonthCharged() boolean
    }

    class HostelAddOn {
        +HostelRoomType roomType
        +Decimal monthlyFee
        +Decimal securityDeposit
        +Decimal damagesDeducted
        +boolean isDepositRefunded
    }

    class Payment {
        +String paymentId
        +String studentId
        +Date paymentDate
        +Decimal totalAmount
        +PaymentMode mode
        +String chequeNumber
        +PaymentStatus status
        +recordBounce(Date bounceDate) void
    }

    class PaymentAllocation {
        +String allocationId
        +String paymentId
        +String installmentId
        +AllocationHead head
        +Decimal allocatedAmount
    }

    class LedgerEntry {
        +String entryId
        +String studentId
        +Date timestamp
        +TransactionType type
        +String referenceId
        +AllocationHead head
        +Decimal debitAmount
        +Decimal creditAmount
        +Decimal runningBalance
    }

    class WithdrawalRequest {
        +String requestId
        +String studentId
        +Date requestDate
        +Date effectiveWithdrawalDate
        +int daysNoticeGiven
        +Decimal tuitionRefundAmount
        +Decimal depositRefundAmount
        +boolean isEligibleForRefund
        +TCStatus tcStatus
    }

    class FeeRevision {
        +String revisionId
        +Decimal percentageHike
        +boolean isBoardApproved
        +Date effectiveDate
        +boolean appliesMidYear
    }

    class CategoryConcession {
        <<enumeration>>
        NONE
        STAFF_WARD
        MERIT
        EWS
    }

    class InstallmentPlan {
        <<enumeration>>
        ANNUAL
        TERM
        MONTHLY
    }

    class InstallmentStatus {
        <<enumeration>>
        SCHEDULED
        DUE
        OVERDUE
        DEFAULTER
        PARTIALLY_PAID
        PAID
    }

    class AddOnType {
        <<enumeration>>
        TRANSPORT
        HOSTEL
    }

    class TransportZone {
        <<enumeration>>
        ZONE_A
        ZONE_B
        ZONE_C
    }

    class HostelRoomType {
        <<enumeration>>
        SHARED
        SINGLE
    }

    class PaymentMode {
        <<enumeration>>
        CASH
        CHEQUE
        ONLINE
    }

    class PaymentStatus {
        <<enumeration>>
        PROCESSED
        BOUNCED
        REVERSED
    }

    class AllocationHead {
        <<enumeration>>
        LATE_FEE
        TUITION
        OTHER_HEADS
        ADD_ONS
        ADVANCE_CREDIT
    }

    class TransactionType {
        <<enumeration>>
        DEBIT
        CREDIT
    }

    class StudentStatus {
        <<enumeration>>
        ACTIVE
        WITHDRAWN
    }

    class HallTicketStatus {
        <<enumeration>>
        ACTIVE
        WITHHELD
    }

    class TCStatus {
        <<enumeration>>
        PENDING_CLEARANCE
        ISSUED
    }

    SiblingGroup "0..1" o-- "0..*" Student : groups
    Student "1" --> "1" FeeStructure : billed_by
    Student "1" *-- "1" InstallmentSchedule : owns
    InstallmentSchedule "1" *-- "1..*" Installment : contains
    Student "1" *-- "0..*" AddOnBooking : subscribes
    AddOnBooking <|-- TransportAddOn : specializes
    AddOnBooking <|-- HostelAddOn : specializes
    Student "1" *-- "0..*" Payment : makes
    Payment "1" *-- "1..*" PaymentAllocation : allocates_to
    Installment "1" o-- "0..*" PaymentAllocation : receives
    Student "1" *-- "0..*" LedgerEntry : tracks
    Student "1" o-- "0..1" WithdrawalRequest : requests
    FeeStructure "1" o-- "0..*" FeeRevision : subjected_to
```

### 3.2 State Diagram: Installment & Payment Lifecycle
Captures installment status transitions, April grace period, late fee escalation, defaulter listing, and cheque dishonor reversals:

```mermaid
stateDiagram-v2
    [*] --> SCHEDULED : Schedule Generated (BR-01)

    SCHEDULED --> DUE : Calendar Due Date Arrived

    state DueChoice <<choice>>
    DUE --> DueChoice : Evaluate Month & Due Date

    DueChoice --> GRACE_PERIOD : April Installment (Within 7 Days)
    DueChoice --> OVERDUE : Non-April Installment (Day Post Due Date)

    GRACE_PERIOD --> OVERDUE : Grace Window Expires (Day 8+)
    GRACE_PERIOD --> PAID : Full Payment Received (Late Fee = Rs 0)
    GRACE_PERIOD --> PARTIALLY_PAID : Partial Payment Received

    OVERDUE --> OVERDUE : Accrue Rs 50/day (Capped at Rs 1,500)
    OVERDUE --> DEFAULTER : Unpaid Dues > 60 Days (Hall Ticket WITHHELD)
    OVERDUE --> PARTIALLY_PAID : Partial Payment Allocated (BR-07)
    OVERDUE --> PAID : Full Outstanding Settled

    DEFAULTER --> PARTIALLY_PAID : Partial Payment (Dues Remain)
    DEFAULTER --> PAID : All Overdue Cleared (Hall Ticket Restored)

    PARTIALLY_PAID --> OVERDUE : Next Assessment Cycle (Balance Overdue)
    PARTIALLY_PAID --> DEFAULTER : Balance Unpaid > 60 Days
    PARTIALLY_PAID --> PAID : Remaining Balance Cleared

    state ChequeBounce <<choice>>
    PAID --> ChequeBounce : Cheque Bounces (BR-10)
    PARTIALLY_PAID --> ChequeBounce : Cheque Bounces (BR-10)

    ChequeBounce --> OVERDUE : Dishonor Processed (Dues <= 60 Days)
    ChequeBounce --> DEFAULTER : Dishonor Processed (Dues > 60 Days)

    PAID --> [*] : Academic Year Concluded
```

---

## 4. Business Rules Synthesis Matrix

| Rule ID | Name | Core Conditions & Calculation Formula | Key Output / Threshold |
| :--- | :--- | :--- | :--- |
| **BR-01** | Installment Plans | **Annual:** 1 payment, 3% discount on net tuition.<br>**Term:** 40% (10 Apr), 30% (10 Aug), 30% (10 Dec).<br>**Monthly:** 10 equal installments (Apr–Jan); Jan absorbs rounding.<br>Plan locked after 1st due date. | Itemized schedule; plan lock enforcement. |
| **BR-02** | Sibling Concessions | 1st child: 0%; 2nd child: 10% on tuition; 3rd+ child: 20% on tuition.<br>Eldest withdrawal triggers dynamic re-ranking from next installment. | Seniority rank; tuition concession %. |
| **BR-03** | Category Concessions | Staff Ward: 50% tuition; Merit ($\ge 90\%$): 25% tuition; EWS: 100% tuition + 50% other heads.<br>Highest category applies; stacks additively with sibling; **capped at 60% on tuition**. | Net concession % per head. |
| **BR-04** | Transport Charges | Zone A: Rs 1,800/mo, Zone B: Rs 2,400/mo, Zone C: Rs 3,000/mo.<br>Mid-month: Joined $\le$ 15th = 100% month; joined $\ge$ 16th = 50% month.<br>Exempt from all concessions. | Monthly transport billing line item. |
| **BR-05** | Hostel Charges | Shared: Rs 9,000/mo; Single: Rs 12,000/mo (includes mess).<br>Security deposit: 1 month rate, refundable minus damages.<br>Exempt from all concessions. | Monthly hostel fee + 1-time deposit. |
| **BR-06** | Late Fees & Defaulters | Rs 50/day overdue; capped at Rs 1,500/installment.<br>7-day grace on April installment (due 10 Apr, late fee starts 18 Apr).<br>Dues > 60 days $\rightarrow$ `DEFAULTER` & Hall Ticket `WITHHELD`. | Late fee debit; Defaulter flag; Hall ticket status. |
| **BR-07** | Payment Allocation | Strict waterfall: 1. Late Fees $\rightarrow$ 2. Oldest Tuition $\rightarrow$ 3. Oldest Other Heads $\rightarrow$ 4. Oldest Add-ons $\rightarrow$ 5. Next Installment.<br>Surplus becomes Advance Credit. | Allocated line items; advance credit ledger. |
| **BR-08** | Mid-Year Admission | Admission Fee: Rs 10,000 flat (no pro-rating).<br>Development Fee: 100% full (no pro-rating).<br>Tuition & other heads pro-rated: Joined $\le$ 15th includes month; $\ge$ 16th excludes month. | Customized mid-year fee schedule. |
| **BR-09** | Withdrawal & Refunds | Tuition refunded only for full unstarted terms with $\ge$ 30 days notice.<br>Other heads non-refundable. Last term withdrawal = Rs 0 refund.<br>TC issued only when net dues = Rs 0. | Refund statement; TC authorization. |
| **BR-10** | Cheque Bounce | Flat Rs 500 bounce charge debited.<br>Credit reversed as of original presentation date.<br>Late fee recomputed retroactively from due date up to current date. | Reversal entry; Rs 500 penalty; late fee adjustment. |
| **BR-11** | Fee Revisions | $\le 10\%$: Mid-year applicable only to pending installments.<br>$> 10\%$: Requires `BOARD_APPROVED` flag; deferred to next academic year. | Revised future installments or rejection error. |
| **BR-12** | Calculation Precedence | 1. Category $\rightarrow$ 2. Sibling Stacking $\rightarrow$ 3. 60% Cap $\rightarrow$ 4. 3% Annual Discount $\rightarrow$ 5. Installment Split $\rightarrow$ 6. Add-ons $\rightarrow$ 7. Late Fees. | Deterministic end-to-end ledger reconciliation. |

---

## 5. Domain Glossary Highlights

- **Fee Heads:** Distinct billing buckets comprising Tuition, Development, Lab, Activity, Exam, and one-time Admission fees.
- **Combined Concession Cap:** Hard 60% ceiling on stacked category and sibling tuition discounts.
- **Waterfall Allocation:** Priority-based settlement of partial payments preventing penalty bypass.
- **Advance Credit:** Overpayment buffer stored on student accounts to clear future installment dues.
- **Defaulter & Hall Ticket Withholding:** Academic restriction triggered automatically when dues exceed 60 days past maturity.
- **TC Clearance:** Mandatory account reconciliation condition requiring zero debit balance before issuing a Transfer Certificate.

---

## 6. Module Ownership & Team Responsibilities

- **Ashwin Varghese (`2462318`):**
  - *Modules:* `student_enrollment`, `sibling_manager`, `concession_calculator`.
  - *Rules:* BR-02, BR-03, BR-08 (onboarding), BR-12 (steps 1–3).
  - *Testing Focus:* Seniority ranking, mid-term withdrawal re-ranking, category selection, additive stacking, and the 60% combined cap.
- **Aveepsa Hatua (`2462319`):**
  - *Modules:* `fee_structure_master`, `installment_engine`, `addon_manager`, `fee_revision`.
  - *Rules:* BR-01, BR-04, BR-05, BR-11, BR-12 (steps 4–6).
  - *Testing Focus:* 40/30/30 term split, monthly rounding residue in January, plan change lock post due date, transport 15th/16th pro-rating, hostel deposit collection, and fee revision thresholds.
- **Axilia Jennifer B (`2462320`):**
  - *Modules:* `payment_allocator`, `late_fee_engine`, `cheque_bounce_handler`, `withdrawal_settlement`, `reporting_cli`.
  - *Rules:* BR-06, BR-07, BR-09, BR-10, BR-12 (step 7).
  - *Testing Focus:* Strict waterfall settlement order, advance credit rollover, April 7-day grace cutoff, Rs 1,500 late fee cap, day 61 defaulter & hall ticket withholding, cheque bounce reversal, and 30-day withdrawal refund criteria.

---

## 7. Critical Edge Case Handlers

1. **Staff Ward who is also a 3rd Sibling (Combined Cap):**
   - *Calculation:* Staff Ward (50%) + 3rd Sibling (20%) = 70%.
   - *Resolution:* Enforce hard cap at **60%** on tuition. Remaining 40% tuition is billed.
2. **Transport Joined on the 15th vs 16th:**
   - *Resolution:* Joined on the 15th bills 100% of the month's fee; joined on the 16th bills 50%.
3. **Payment on the 7th Day of April Grace Period:**
   - *Resolution:* Payment on 17 April incurs Rs 0 late fee. Payment on 18 April accrues late fees starting from day 8.
4. **Eldest Sibling Withdrawing Mid-Term with Re-ranking:**
   - *Resolution:* Past installments remain unchanged; remaining siblings re-rank from the next upcoming installment (2nd child becomes eldest and pays 100%; 3rd becomes 2nd and gets 10%).
5. **Bounced Cheque for an Installment Already Past Late Fee Cap:**
   - *Resolution:* Debit Rs 500 penalty; late fee remains capped at Rs 1,500 (total penalty = Rs 2,000).
6. **Mid-Year Admission on the 16th:**
   - *Resolution:* Admission month is excluded from remaining academic months pro-ration. Admission fee (Rs 10,000) and Development fee are charged in full.
7. **Withdrawal Notice Given Exactly 30 Days Before Term Start:**
   - *Resolution:* Notice $\ge 30$ days is valid; tuition for that unstarted term and subsequent unstarted terms is refunded. Non-tuition heads are non-refundable.
8. **Monthly Plan Rounding Residue on January Installment:**
   - *Resolution:* Installments 1 through 9 take integer floor $\lfloor \text{Total} / 10 \rfloor$; installment 10 absorbs all residual fractions.

---

## 8. Clarification Questions (Marked for University Review)

1. **Annual Plan Due Date:** The PDF defines Term due dates (10 Apr, 10 Aug, 10 Dec) but does not state an explicit single date for the Annual plan. *Assumed:* 10 April matching Term 1.
2. **Monthly Plan Due Dates:** The PDF defines 10 monthly installments (Apr–Jan) without specifying the calendar day of each month. *Assumed:* 10th of each respective month.
3. **Mid-Year Admission Pro-ration Denominator:** Does the pro-ration formula use 10 academic months (Apr–Jan) or 12 calendar months? *Assumed:* 10 academic billing months.
4. **Twins / Multiple Sibling Seniority:** When siblings have identical admission dates and ages, how is eldest determined? *Assumed:* Student ID alphanumeric order.
5. **Damages Exceeding Hostel Deposit:** If assessed hostel damages exceed the 1-month deposit, does the excess debit to the student ledger and block TC issuance? *Assumed:* Yes, added as an unbilled debit.
6. **Defaulter Status Restoration:** If a defaulter makes a partial payment that brings overdue days or amounts down without fully clearing the balance, is hall ticket withholding lifted? *Assumed:* Clearance of all overdue balances is required to restore hall ticket status.
