# Week 2 integration verification

The integration branch starts at origin/main revision 9ea776a. On Python 3.11, the complete suite passed before integration (68 passed, 0 failed) and after integration (71 passed, 0 failed). Run python -m pytest from the repository root.

The integration tests exercise a third sibling with Staff Ward status, an EWS student, and an enrollment outside its effective dates. They verify the annual discount after the cap, the separate EWS reduction on standard non-tuition heads, undiscounted transport, late-fee priority, historical cutoffs, advance rollover and the day-61 withholding threshold.

The full-year adapter uses the concession profile for the supplied assessment date. Supply an effective schedule version for historical reports or a change of entitlement. Payment replay takes original installment demands and chronological payment history, applies previous credit on maturity, and preserves caller order for same-day payments. The schedule exposes aggregate other-head and add-on balances. A finer split requires the schedule owner's head-level breakdown. Hostel deposits are tracked separately by the hostel account.

Open policy questions include monthly rounding (whole rupees in the BR-01 example versus paise in the schedule module), same-day posting order, where to bill a service activated after its installment due date, and the mid-year proration denominator. The integration preserves the upstream schedule and its allocation choices. The tested full-year path uses one effective schedule version.
