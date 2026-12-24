# PS-113 financial decision log

These entries supplement decisions 01–13 in the design report. They describe the current implementation while the team awaits clarification. On 21 December 2026, 10 SECONDS confirmed that the sample files and 35 visible expected ledgers had yet to be released. All examples below use synthetic data.

## 14. Withdrawal dues and TC clearance (BR-09)

The ledger tests clearance against amounts due at the assessment date. Other heads retain their scheduled dates because the rule calls them non-refundable but does not define acceleration or cancellation.

For example, on a term plan with no add-ons, let D002 pay INR 29,600 on 10 April and withdraw on 31 July after notice on 11 July. The July balance is zero and the TC status is ISSUED. On 10 August, INR 6,000 in non-tuition charges falls due and the computed status becomes BLOCKED. This is a recalculated eligibility flag. The engine does not record permanent certificate issuance. Confirm whether to cancel future charges, collect them on withdrawal or keep the original dates before relying on this result.

## 15. Annual tuition, credit and deposits (BR-05, BR-07, BR-09)

The caller supplies dated term shares that must add up to discounted annual tuition, since the annual plan gives no term weights. D001 uses 27,936 + 20,952 + 20,952 = INR 69,840. The two qualifying paid shares give INR 41,904 in refundable tuition. Advance credit stays separate to avoid counting it twice. The last term has no unstarted tuition to refund. Deposit clearance remains independent of the tuition restriction, subject to verified damages and outstanding dues. Confirm the shares, cash return of credit and last-term deposit treatment.

## 16. Effective dates for services (BR-04, BR-05)

The engine uses the transport start rule for hostel starts as well. A start through the 15th costs a full month and a later start costs half. Removal through the 15th defaults to half a month, with a full month thereafter for an existing service. A late start and removal in the same month cost half. Route and room changes through the 15th apply to the current month and later changes to the next month. The original deposit carries forward without a top-up. Matching charges to covered months can change an earlier billed block when later events become known. Confirm whether to move adjustments to the next due date and whether an upgrade needs a deposit top-up.

## 17. Cheque penalties and deposits (BR-05, BR-06, BR-07, BR-10)

The engine posts the INR 500 cheque penalty as a separate other-head demand on notification and the hostel deposit as a separate add-on demand at activation. After late fees, the allocator processes matured demands in due-date order and keeps the supplied installment order for ties. Neither standalone item creates another daily late fee. This avoids multiplying the per-installment cap. Confirm priority and independent arrears treatment for both items.

## 18. Rounding and EWS relief (BR-01, BR-02, BR-03, BR-12)

For whole-rupee annual totals, the monthly split rounds the combined regular payment down to a whole rupee. January takes the remainder. INR 100,003 yields nine payments of INR 10,000 and one of INR 10,003. For fractional totals the engine splits tuition and other heads to paise and balances the last payment. This preserves the annual total. EWS keeps the full tuition waiver and halves standard other heads even when a sibling qualifies, so the ordinary 60% cap cannot reduce EWS relief. Confirm the rounding unit and EWS exception.

When guidance arrives, update the affected decision, add a regression example and rerun the full suite. Compare the supplied ledgers by student, assessment date, head, allocation and closing balance before reporting official validation.
