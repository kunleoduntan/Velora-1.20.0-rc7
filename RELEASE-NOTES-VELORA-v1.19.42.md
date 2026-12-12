# Velora v1.19.42 — Automatic DocType navigation and CareMatrix corrective release

Baseline: integrated v1.19.41. Framework 1.19.42; CareMatrix 2.7.0; VeloraERP remains 2.106.30 (unchanged). All bundled apps retained. Source candidate only; not production qualified.

## Automatic UI and module placement
- Reuse existing generic ListView and form engines, not a separate generated React component. Standard list controls and record actions remain metadata- and permission-driven. Import is now explicitly gated using the existing import permission policy (legacy create/write fallback where no role declares import).
- Successful metadata mutations invalidate client caches and refresh the DocType, report and application hub catalogue. Returning focus to the browser also refreshes the catalogue. No real-time push across browsers. Company/session boundaries remain intact.
- Branded sidebar preserves configured entries and adds readable unlisted documents in module sections. Existing hub sections are retained. Company-created and otherwise unclaimed documents use a unique matching app/module hub, or an independent module fallback where ownership is ambiguous. App-owned documents can use their application fallback hub. Hidden and child documents are excluded from normal catalogue. No automatic permission grants.
- Document Types Centre exposes the standard list route for visible parents. The underlying record APIs still enforce permissions.
- Company-owned definitions now retain previous versions (revision digest, actor, time, UUID). GUI edits pass expected revision to reject stale sequential saves. Legacy callers may omit it. Manager-only inspection and guarded cosmetic restoration, with current revision required; structural changes, field removal/addition, naming, validation and permissions changes cannot be rolled back by this mechanism. No historical data restore or comprehensive concurrency guarantee.

## CareMatrix
- Capitation-only ERP HMO remittances can be reversed through the original native ERP Receipt after verifying source document, posted invoice, currency/rate, receipt identity, customer, exact amount and WHT allocations, and exclusive ownership. Direct cancellation/deletion of a receipt referenced by an active remittance is blocked. Claim and mixed remittance reversal remain blocked. Standalone reversal retained. No direct GL manipulation or new accounting engine.
- Patient Payment validates that any referenced admission or appointment belongs to the same patient, including advances/refunds.
- Standalone operation and existing reconciled backend selection retained. Historical refunds with ambiguous original receipt remain blocked; no inferred allocations. Conditional ERP selectors remain outstanding.

## Batch status
86 historical refund reconciliation: unresolved historical references remain fail-closed.
87 HMO reversal: ERP capitation tested, claim/mixed pending.
88 patient confidentiality/safety: narrow patient-reference improvement, broader qualification pending.
89 conditional ERP selectors: pending.
90 Document Types Centre and module navigation: source implemented and server/helper tests passed; naming series integration pending.
91 metadata history: company-definition history and cosmetic rollback only.
92 customization transfer: previous atomic extension import retained; full company definition/script/workflow transfer pending.
93 large-report optimisation: pending.
94 regression: targeted final tests and complete baseline CareMatrix regression; full cross-app suite not run.
95 release qualification: static and SQLite checks; full React build/browser/PostgreSQL blocked.

## Executed evidence
- Complete CareMatrix baseline prior to final remittance and patient-reference changes: 85 passed (309.35 s).
- Final CareMatrix integrated tests plus cross-patient admission rejection: 7 passed (33.61 s).
- Final framework company objects/collisions/extensions/hubs: 30 passed (4.81 s).
- Navigation Node helper tests: 8 passed. Included in release_gate.sh.
- Syntax-only TypeScript transpilation passed for api.ts, App.tsx, hubs.ts, types.ts, ListView.tsx, ObjectManager.tsx. Not full typecheck or browser testing.
- Release preflight: zero errors/warnings; retired Frappe UI check passed; static audit reports no issues or duplicate DocType names. Static audit cannot establish runtime safety.

## Deployment gate
DO NOT deploy new backend with retained old compiled Desk. Offline npm cache incomplete, Chromium absent, psycopg absent, and disposable PostgreSQL test DB not configured. Run scripts/release_gate.sh on a properly provisioned QA system. Use a dedicated disposable QA PostgreSQL database, not production. A successful full Desk build, browser verification and full regression are mandatory before live deployment. Existing company customizations, patient-level permissions, historical refund mapping and integrated clinical workflows need staging review. No claim of production certification.
