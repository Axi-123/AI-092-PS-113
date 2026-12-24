# Axilia Jennifer B (2462320) — Week 3 financial rules

Local branch feature/axilia-financial-rules starts at Week 2 commit eccbc87. The Python 3.11 full suite passed all 96 tests (71 existing and 25 additional cases). Reproduce from the repository root with python -m pytest -q. The additional cases use synthetic inputs.

## Cheque reversal (BR-10, E05)

Pass immutable ChequeBounce events to integrated_reports or financial_reports. Payment.method defaults to UNSPECIFIED for existing callers. Explicit CHEQUE payments can be reversed once. A report before notification shows the cheque as originally known. From notification onwards the replay omits that payment at presentation, reapplies all later valid receipts and advance credits using BR-07, and recalculates BR-06 fees. Ledger history retains the original cheque and its offsetting reversal. The separate INR 500 charge enters demand on notification. A cheque for INR 15,000 due August 10 and bounced August 25 gives 15,000 + 750 + 500 = 16,250. After the installment cap, total penalties are 2,000. Replaying identical input has no side effects.

## Withdrawal (BR-09, E07)

Supply actual term starts, notice and effective dates, tuition charged and paid per term, deposit held and verified damages. Compare written notice against each term start independently. Exactly 30 days qualifies when withdrawal takes effect before that term starts. For eligible tuition of 30,000 with 20,000 paid, 20,000 is refundable and 10,000 is cancellable unpaid tuition. Started terms and non-tuition heads generate no tuition refund. A deposit of 9,000 with damages of 1,000 gives 8,000 releasable on clearance. Excess damages become collectible and can be paid through the ledger. Clearance reports refund entitlement and TC eligibility, independently of cash disbursement.

Use term_start on tuition demand lines for automatic cancellation and reversal-aware refund calculation. For a mapped term supply the entire issued charge breakdown. Where the team supplies only aggregate annual or installment totals, the caller must supply corrected paid tuition per term and a schedule version reflecting cancelled dues. Reports apply payments on the effective date before cancelling open, eligible tuition. The remaining debit balance, including accrued fees and excess damages, must reach zero to release the TC.

## Reporting and handoff

financial_reports accepts dated Demand lines with actual head names (for example development, lab, transport and hostel) and their BR-07 allocation group. integrated_reports also accepts an itemized mapping keyed by student and installment ID. Each group's detail must sum to Aveepsa's schedule amount. Without authoritative detail the existing aggregate schedule display is preserved. Both paths provide the dated fee demand, ledger, advance balance and defaulter list. The withdrawal statement is available as student_ledger(student_id).clearance. Supply original issued charges and a dated transaction history, never today's residual balances as original charges.

## Clarifications to confirm

- Confirm whether earlier reports should be restated before bounce notification. Current historical views use information known by the requested cutoff.
- BR-07 does not explicitly rank bounce charges or excess damages. The adapter treats them as separately dated other charges with no additional daily fee. Standalone administrative charges block clearance but do not independently trigger academic defaulter status.
- Confirm whether the last-term restriction overrides a refundable hostel deposit. The implementation treats it as a tuition restriction and settles the deposit separately on clearance. It keeps advance credit visible separately from refund entitlements.
- Confirm intraday posting, treatment of unutilized add-ons, and term attribution for annual or monthly tuition. Existing schedules aggregate other heads and add-ons. Supply itemized source amounts and term dates to avoid guessing their distribution.

The new tests cover original-date replay, later payments, consumed advance, one-time charge and cap, invalid or duplicate events, exact notice boundaries, last-term withdrawal, deposit recovery, partial paid tuition, TC blocking, cancellation of advance-billed tuition, reversal of a refundable cheque, historical snapshots, individual heads and student isolation. Comparison against official sample ledgers still requires the official inputs and expected outputs.
