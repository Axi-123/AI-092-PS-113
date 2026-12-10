# Domain Model: Class Diagram (PS-113)

The following Mermaid UML class diagram depicts the core entities, attributes, relationships, and multiplicities for the School Fee Management Engine, aligned with business rules BR-01 through BR-12.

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

    %% Relationships and Multiplicities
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

---

## Multiplicity & Structural Clarifications

- **SiblingGroup to Student (`0..1` to `0..*`):** A student may belong to zero or one sibling group; a sibling group aggregates zero or more enrolled siblings.
- **InstallmentSchedule to Installment (`1` to `1..*`):** Annual plan has 1 installment; Term plan has 3 installments; Monthly plan has 10 installments.
- **Payment to PaymentAllocation (`1` to `1..*`):** Every incoming payment is decomposed into one or more line-item allocations following the BR-07 waterfall hierarchy.
- **WithdrawalRequest (`0..1` per Student):** A student can have at most one final active withdrawal request leading to account settlement and TC issuance.
- *Clarification Required:* Whether past archived payment allocations remain linked after a cheque bounce reversal or are marked reversed in place.
