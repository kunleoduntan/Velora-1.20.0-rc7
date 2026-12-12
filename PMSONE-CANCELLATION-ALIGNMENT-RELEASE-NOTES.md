# Velora rc7 — PMSOne cancellation alignment (corrective staging source)

## Authoritative architecture and baseline
Reviewed the latest user-supplied `Velora-1.20.0-rc7-audit-fixes (2).zip`, the integrated installation baseline, and the subsequent cancellation experiment. The established ERP cancellation contract intentionally removes active postings and releases dependent effects, retains the cancelled source and protected Posting Cancellation Log, and protects closed periods. The standard ListView already hides cancelled submittable documents unless explicitly requested; summary reporting already excludes them. No replacement cancellation engine, global list filter, or new report was introduced.

This package is based on the integrated source before the experimental ordinary receipt/stock append-only changes. All VeloraERP runtime files are byte-for-byte identical to `Velora-1.20.0-rc7-Integrated-Installation-Source.zip`, including the previously integrated scoped advance application/refund corrections. All framework runtime and frontend files are also preserved from that baseline. The experimental cancellation-corrections archive must not be used as a replacement architecture. This is a source selection, not a rollback or migration of an existing live database. If the experimental archive has already been deployed and used, reconcile the actual database and cancellation history before changing source; do not delete or convert posted records manually.

## PMSOne corrections
- Permission-aware operational record enumeration now excludes cancelled submittable documents, consistent with the existing ListView policy. Raw audit and validation queries are unchanged.
- Cancelled reservation folio enquiry is rejected; cancelled billing requests are excluded from active charge-detail links.
- Cash receipt, tender, cash session and till reports do not include invalid or cancelled ERP receipt amounts as active totals. Historic count evidence is retained; invalid reconciliation is flagged for review instead of manufacturing a new physical count.
- Linen consumption and kitchen cost reports suppress quantities/costs that no longer have valid posted ERP stock evidence. The historical evidence documents remain accessible; no second ledger or stock posting is created.
- Existing reservation and room-block release behavior, framework permissions and financial correction workflows remain in place. No extra DocTypes, reports or versions were added.

## Qualification
Two mandatory native cancellation contract tests verify removal of ordinary receipt and stock reconciliation postings, restored balances and exact protected ledger snapshots; three installation gate tests also passed (5 passed total). The qualification gate now tests this established contract rather than mandating the experimental global append-only architecture. PostgreSQL gate retains advance transaction coverage. Earlier qualification notes asserting a universal append-only requirement are historical and superseded by this review.

Targeted PMSOne tests: 24 passed on initial run, one new summary assertion failed because a report header has no measure value. Corrected assertion to count only data rows; that test passed on rerun. Total 25 distinct targeted PMSOne tests passed. A wider ERP regression command timed out after 13 progress indicators with no completed summary; do not count it as a pass. Full ERP/PMSOne regression, fresh frontend build, browser verification, PostgreSQL and production qualification remain outstanding. Prior test results are not new test runs.

## Installation and release status
Use staging with the existing integrated installation procedure, back up first and rebuild Desk with the supplied build script. No fresh React bundle generated here. The previously recorded frontend dependency blocker is unchanged. The protected cancellation log is the original architecture; this review does not certify append-only active ledgers or all cancellation paths. Financial and inventory cases beyond these tests and remaining functional closure items require audit. No new feature expansion. No production certification.
