# Velora v1.19.44 — Batches 106–115 corrective candidate

Framework 1.19.44; VeloraERP 2.106.31 (unchanged); CareMatrix 2.7.2. Existing applications retained. No new DocTypes. See qualification results below; not a production-qualified build.

- Standalone naming overrides through the existing Document Types Centre: manager-only write API, validated pattern, restore definition without resetting any counter. Stored per company and DocType. ERP Naming Series Rule remains authoritative when present. Standalone pattern retained but dormant when ERP is installed; review and transfer it explicitly before issuing further documents. No counter changes or automatic rule migration. Existing application files remain unchanged.
- CareMatrix: stricter deposit provenance checks for refund selection and native noncash allocation; exact originating patient payment, submitted ERP receipt, posted batch, base-currency configuration and exact exchange rate, single unapplied customer credit, amount equality. Mismatches fail closed. Additional read checks for admission, appointment and selected original deposit in deposit/refund APIs.
- Patient Refund Linkage Review: manager-only, explicit patient selection and permission-aware source reads, native Excel export. Identifies missing and inconsistent healthcare refund references. No financial adjustments, inferred attribution, certification of balances or identification of unrelated ERP refunds. Actual legacy reconciliation remains manual.
- Duplicate-entry messages retain field labels and now say 'already exists'; no constraint changes. Existing import and master-data tests can distinguish duplicate failures again.
- Existing automatic DocType discovery, UI, hub/sidebar, metadata transfer, report layout and script facilities retained; no new complete visual designer, automatic dashboard provisioning, advanced transfer or database streaming in this batch.

## Verification
- Broad framework run interrupted after 1,360 outcomes (1,352 pass markers, 3 fail markers, 5 skips; about 54% of the 2,509 collected tests). These are observed progress markers, not a completed pytest summary. The interrupt itself produced a fixture teardown traceback. All three identified failing assertions were subsequently addressed: two duplicate-entry message mismatches and the required version-named release notes. The two message mismatches were separately reproduced before correction.
- Final versioned source: 40 selected framework tests passed (includes the three previously failing assertions, naming, document types, company objects, hubs, report preferences and extension transfer).
- CareMatrix: 18 selected SQLite tests passed on the functional source before version-only updates and framework duplicate-message correction (integrated billing, new linkage report, Excel export, folio, API, inventory routing). Earlier six integrated tests passed; overlapping tests not added to the count.
- Node: 8 navigation cases, 14 report layout/formatting cases and 4 native TypeScript cases passed. Transpile-only syntax checks on changed api.ts and ObjectManager.tsx passed; not a React typecheck.
- Static audit: 3,356 Python files, 1,400 JSON files, 1,104 file-based DocTypes, no reported static issues or duplicate DocTypes. Release preflight 0 errors/warnings; no retired Frappe UI assets detected.

## Batch disposition
106 automatic UI/navigation: existing API and Node regressions passed; browser qualification outstanding.
107 visual form and child-table designer: previous functionality retained, further integration outstanding.
108 standalone naming series: manager UI source and backend implemented; backend tests passed.
109 workspace shortcuts/dashboard configuration: existing module hub logic retained and tested; no new widget provisioning.
110 metadata transfer/restoration: existing atomic transfer tested; full definition/script/workflow transfer and structural rollback remain pending.
111 CareMatrix financial reconciliation: stricter source and amount checks, read-only refund linkage review implemented and tested; historical attribution remains manual.
112 clinical privacy, HMO and conditional selectors: additional linked-record API checks implemented; targeted folio/API and capitation tests passed; broader clinical controls, claim reversal and conditional selectors remain open.
113 report performance: previous column/layout optimization regression passed; no new database streaming or load benchmark.
114 broad ecosystem regression: interrupted framework run, three identified failures corrected/retested; complete final regression and other app suites not executed.
115 release qualification: blocked. Chromium available, but npm offline cache incomplete, psycopg absent, and no dedicated disposable PostgreSQL QA database configured. No full frontend compilation, browser UAT, PostgreSQL concurrency, wheel installation or production certification. The compiled Desk remains the baseline stale bundle; do not deploy updated backend alongside it. Run `sh scripts/release_gate.sh` on a correctly provisioned QA host. CareMatrix is included in integrated source but remains independently installable; no automatic company install.
