# Velora v1.19.43 — Corrective development, batches 96–105

Baseline: v1.19.42 integrated archive. VeloraERP 2.106.31; CareMatrix 2.7.1. All existing applications retained. Source development candidate; not production qualified. No new DocTypes.

## Implemented changes
- Document Types Centre: manager-only, read-only naming preview shows definition rule, effective override, date-resolved prefix, current counter and estimated next free name. Preview neither increments nor reserves a counter; it skips existing names and caps the search at 1,000 occupied candidates. Non-series rules return no example. ERP-installed sites can open the existing Naming Series Rule list/record; standalone company-created types retain the existing visual definition editor. No new naming engine or standalone installed-app rule editor.
- ERP Naming Series Rule sync reads all pages rather than silently dropping rules beyond 1,000. Existing rules, counter semantics and date tokens remain unchanged. Concurrent rule administration on PostgreSQL is not qualified.
- Company-owned definition editor: drag handle for ordering fields, with existing keyboard arrow controls retained. Preview-before-save remains mandatory. This is field-order editing, not a new full layout or child-table designer.
- Report performance: cap-aware auto-width computation stops scanning once the maximum width is reached; reuse Intl.NumberFormat instances rather than creating one for each numeric cell. All rows remain in the report result and Excel exports; no sampling, pagination or truncation of accounting data. The existing Pick Columns, zero/false retention, compact filters, saved preferences and grouping are preserved. Server-side large-data performance and full browser performance are not qualified.
- CareMatrix: native Unapplied Settlement guard rejects an ERP receipt whose source type/name does not match the original Patient Payment reference. Existing coarse hospital-wide settings-row lock retained; no new concurrency mechanism. Historic untraceable receipts must be reconciled; no inferred records or ledger postings. Standalone mode retained.

## Batch status
96 automatic DocType catalogue/navigation: existing implementation retained; SQLite API and Node helper regression passed. Live UI not qualified.
97 naming series: read-only preview and native ERP rule navigation implemented; ERP pagination fix tested. Standalone installed-app naming override management remains pending.
98 form/child designer: company field drag reorder source implemented; full layout integration pending.
99 workspace shortcuts and configurable dashboard widgets: existing module auto-discovery retained, navigation tests passed; no new dashboard auto-provisioning.
100 metadata customization transfer/restoration: earlier functions retained; broader transfer remains pending.
101 CareMatrix financial reconciliation: receipt source lineage strengthened and tested; historical refunds and claim/mixed remittances still restricted.
102 clinical security and ERP selectors: prior controls retained; broad qualification and conditional selectors pending.
103 report performance: bounded width scan and formatter reuse implemented and tested; no full scale benchmark or database streaming.
104 cross-application regression: targeted framework, ERP and CareMatrix tests only.
105 release qualification: blocked on npm/PostgreSQL prerequisites; fresh browser build not verified.

## Executed tests
- 29 framework SQLite tests: naming preview (no counter consumption, collision skip, override, permission rejection, invalid date), company objects, Document Types Centre, report preferences and app hubs.
- 3 ERP SQLite/pagination tests: existing series behavior/validation and simulated 1,003-rule pagination.
- 6 final CareMatrix integrated SQLite tests: patient deposit/invoice/refund, noncash settlement/reversal, source lineage mismatch and capitation remittance reversal. The first 6-test run preceded final source check; do not double-count.
- 8 Node navigation tests, 12 existing report layout tests plus 2 new cap-width/numeric formatting cases. 60 targeted tests/cases passed total (38 Python, 22 Node).
- Syntax-only transpilation of 5 modified TS/TSX source files. Not a full React typecheck.
- Static audit: 3,354 Python files, 1,399 JSON files, 1,104 file-based DocType definitions; no issues or duplicate DocTypes reported. Release preflight zero errors/warnings; retired Frappe UI check passed.

## Release restrictions
Chromium executable is now available (/usr/bin/chromium). npm registry ping failed (EAI_AGAIN); offline cache incomplete. psycopg and a dedicated disposable PostgreSQL QA DB remain unavailable. The retained compiled Desk is stale: DO NOT deploy the updated backend with it. Run `sh scripts/release_gate.sh` on a provisioned QA system (fresh npm dependencies, dedicated disposable PostgreSQL database, browser) before production. Full cross-app and CareMatrix regression, PostgreSQL concurrency, historical refund reconciliation, clinical privacy and safety, conditional ERP selectors, full metadata transfer, naming management for standalone installed app types, dashboard and form-design qualification remain outstanding. No production certification claimed.
