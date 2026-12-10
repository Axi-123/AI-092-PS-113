# State Diagram: Installment & Payment Lifecycle (PS-113)

The following Mermaid state diagram captures the complete lifecycle of fee installments, payments, cheque dishonors, and student withdrawal clearance, consistent with rules BR-01 through BR-12.

```mermaid
stateDiagram-v2
    [*] --> SCHEDULED : Schedule Generated (BR-01)

    SCHEDULED --> DUE : Calendar Due Date Arrived

    %% April grace period branch vs standard overdue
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

    %% Cheque Bounce / Reversal Loop
    state ChequeBounce <<choice>>
    PAID --> ChequeBounce : Cheque Bounces (BR-10)
    PARTIALLY_PAID --> ChequeBounce : Cheque Bounces (BR-10)

    ChequeBounce --> OVERDUE : Dishonor Processed (Dues <= 60 Days)
    ChequeBounce --> DEFAULTER : Dishonor Processed (Dues > 60 Days)

    note right of ChequeBounce
      BR-10 Action:
      1. Debit Rs 500 bounce fee
      2. Reverse payment credit as of original date
      3. Recompute late fee retroactively
    end note

    PAID --> [*] : Academic Year Concluded
```

---

## State Transition Rules & Invariants

1. **SCHEDULED $\rightarrow$ DUE:** Triggered when the calendar date equals the installment due date (10 April, 10 August, 10 December for Term plan; monthly 10th for Monthly plan).
2. **April Grace Period:** Applied strictly to the April installment; late fee begins accruing only on day 8 (18 April).
3. **OVERDUE $\rightarrow$ DEFAULTER:** Triggered automatically on overdue day 61. Exam hall ticket status is changed from `ACTIVE` to `WITHHELD`.
4. **Cheque Bounce Transition:** When a cheque payment bounces (BR-10), the credited amount is reversed, a Rs 500 bounce charge is debited, and the installment returns to `OVERDUE` or `DEFAULTER` based on the original due date.
5. **Withdrawal and Clearance:** A withdrawing student's account transitions to `TC_ISSUED` only when all installment states are `PAID` and no net debits remain on the ledger.
6. *Clarification Required:* Whether a student remains in `DEFAULTER` status if a partial payment reduces overdue days below 60 or if full settlement is mandatory for status restoration.
