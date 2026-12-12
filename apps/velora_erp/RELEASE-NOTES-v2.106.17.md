# Velora 1.19.20 / VeloraERP 2.106.17 — Financial Control Evidence

Baseline: actual v1.19.19 framework archive and bundled ERP v2.106.16. No manufacturing or frontend renderer changes. EnergyOne remains unchanged.

## Implemented
- Existing opt-in Daily Control Reconciliation scheduler captures the first successful full current-state scan of each date. The settings row is locked for the capture, with a deterministic daily snapshot identifier. Repeated same-day execution retains the original evidence; notification calls retain their existing date-key deduplication mechanism.
- Financial Control Snapshot stores normalized observations, counts, capture date and UTC capture time. Snapshot records cannot be edited or deleted through normal document lifecycle methods. Capture and register updates are atomic; the 20,000 observation/case limits fail rather than truncate.
- Financial Control Exception register retains first seen, last seen, last checked, latest evidence and result. Exact comparison identity uses scope, account, comparison basis, source/party and currency; missing-account comparisons additionally distinguish source identity. A later explicitly reconciled observation closes a case, a recurrence reopens it, and absence alone leaves the case unresolved as Not Observed. This is not formal financial approval. No automatic balancing journals.
- Native Excel reports: Financial Control Snapshot History, Financial Control Exception Register, Financial Control Readiness. Added to existing Accounting Documents hub. Readiness is advisory, tests freshness, nonempty population, exceptions, coverage/review counts and persistent unresolved cases. It does not close periods.
- Bank Transaction Processor marks an exact active Payment/Receipt collision as an exception while saving/reviewing a draft (bank, direction, date, normalized reference and amount). The locked generation duplicate guard is retained and shares the same helper. This does not confirm a match or adopt a pre-existing voucher, and does not disclose the matched document identity.

## Security and qualification
New persisted history contains privileged aggregate financial information, including payroll balances. Access is Administrator-only by default, including report execution and snapshot capture. Delegated role-aware history access, manual case assignment, acknowledgements, escalation and sign-off remain outstanding. Existing live report permissions are unchanged. Existing opt-in scheduler and configured notification mechanism are reused; no hardcoded recipient.

Snapshots capture current-state data, not reconstructed historical balances; first successful daily snapshot may become stale within the same day. PostgreSQL transaction isolation/concurrency must be qualified before relying on snapshot consistency under concurrent postings. Existing compiled Desk assets are unchanged; the earlier pending React production rebuild and live browser tests remain deployment gates. No new manufacturing functionality. No live server changes.

## Validation
- Focused pytest: 13 passed (new lifecycle and bank duplicate tests, existing financial monitor tests and control-reconciliation unit tests).
- Lifecycle test uses synthetic successive-day observations; existing monitor tests use populated SQLite finance data and scheduled notification trigger.
- All three new reports executed/exported to XLSX in integration test; direct edit/delete, restricted user access and duplicate generation rejection tested.
- Broader combined regression timed out after 12 passing indicators; no full-suite claim.
- Release preflight: zero errors/warnings. 1,045 ERP Python files AST parsed, 432 JSON files parsed.
- ZIP integrity verified at packaging.

## Remaining
Automatic adoption/matching of already-posted vouchers, delegated exception workflow, unapplied settlement completeness, independent statutory reconciliations, multi-offset and coding enhancements, realized FX, IFRS 9 effective-interest schedules, universal control-account audit, production frontend build and PostgreSQL/browser qualification. No automatic accounting corrections or period closing.
