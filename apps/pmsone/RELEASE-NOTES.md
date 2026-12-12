# PMSOne Stage 1 corrective handoff — v1.0.0a16

**Staging only. Stage 1 remains OPEN / NO-GO for production.** Alpha 15 functional scope remains frozen. This is a corrective release, not a feature batch or Beta release. Requires the cumulative VeloraERP Stage1 Advance Closure patch on the supplied rc7 baseline (internal 1.20.0rc6) for advance utilisation. No additional DocTypes, reports or console views.

## Completed in this correction
- Existing PMS Guest Deposit record now locks the referenced native Receipt before revalidating it and rejects prior submitted/cancelled applications that do not match its reservation. On ERP settlement submission, the installed-app hook prevents application of a linked deposit to an unrelated invoice or another guest payer. Native ERP owns approval, posting and capacity. The receipt cancellation hook prevents legacy destructive cancellation of a receipt linked to a submitted PMS deposit. It does not provide a new cancellation route for original deposit receipts.
- Existing PMS Deposit Evidence report now derives posted advance applications, refunds, draft refunds and recorded unused principal from the corrected ERP source documents and original posting evidence. Cancelled utilisations require verified linked reversal pairs. The report suppresses derived totals on restricted or inconsistent evidence. Residual principal is not an authorised refundable or available balance; ERP validates capacity at posting. Report reads current evidence, not an as-of financial statement. Existing folio note clarifies that posted applications already reduce invoice outstanding; deposits must not be deducted twice. No financial writes from PMSOne.
- Finance staff continue to create the native Unapplied Settlement and Payment (Customer Refund) documents; no automatic checkout posting or new payment interface. Refund source references remain native. The tested path is simple single-line base-currency advance and ordinary guest invoice; split payer and historical edge cases need further qualification.

## Verified test evidence
67 distinct PMSOne regression tests passed on SQLite (14 + 32 + 22 less one repeated test). Test scenario: deposit 150, original invoice 150, applied 100, refunded 50, invoice outstanding 50 and unused original principal 0. Cancelling application and refund restored invoice outstanding to 150, cash to 150 and advance liability to 150, with the corrected ERP's exact linked reversals. Rejected unrelated invoice, original deposit receipt cancellation, and restricted front-desk utilisation visibility; Excel export passed. Previous cumulative ERP patch files were verified byte-for-byte identical to the prior tested patch (35 tests previously passed, not rerun this turn). No schema changes in PMSOne.

## Stage 1 sign-off tracker
| Gate | Status |
|---|---|
| Native advance application and refund, shared source limit | Implemented; previously tested in ERP |
| Scoped append-only advance utilisation reversal | Implemented; previously tested in ERP and exercised from PMS |
| PMS deposit application/refund integration and reconciliation | Implemented for tested scope; SQLite passed |
| ERP-wide immutable account ledger | BLOCKER: legacy destructive cancellation remains for other transactions |
| Immutable inventory ledger | BLOCKER: legacy cancellation still requires correction and verification |
| Credit notes and changed-price corrections | OPEN |
| ERP-backed cash drops and payouts | OPEN |
| Atomic mixed-tender checkout | OPEN |
| Event fulfilment and native billing | OPEN |
| Group booking financial reconciliation | OPEN |
| Automatic financial dimensions and property profitability | PARTIAL: existing attribution mapping, not comprehensive automatic propagation |
| Full integrated financial and all-app regression | PARTIAL: PMS suite and prior scoped ERP suite only |
| PostgreSQL concurrency, native browser, migration/upgrade, recovery and UAT | NOT QUALIFIED |

## Handoff and installation precautions
Use the staging bundle only. It includes the complete corrected PMS application, previously tested cumulative ERP patch and original ERP documentation. Do not replace a newer VeloraERP checkout with older rc7 code; compare per-file hashes and merge. Back up staging, verify restore, apply compatible ERP correction and PMS source, migrate the relevant company database using normal Velora procedures, rebuild/restart per installed framework and execute the recorded tests. ERP metadata changes from the previous patch require migration; an existing database upgrade was not tested. Do not roll back posted financial changes by reverting code alone. Production and Beta sign-off are withheld. No further feature expansion.
