# Velora v1.20.0-rc3 — Advanced Visualisation

Baseline: exact v1.20.0-rc2 integrated archive. Framework version 1.20.0rc3 (PEP 440); VeloraERP 2.106.32; CareMatrix 2.7.2. This is a partial implementation of batches 21–30, and a source release candidate, not a production-qualified installation.

## Implemented
- Account-level module dashboard layout save/load, ordered selection of up to four authorised reports, move earlier/later controls and normal/full-width tiles. Reuses company-local report_layout storage with a namespaced key and validated dashboard layout schema. Only report names and presentation widths are stored. On retrieval, the current permitted catalogue is applied again; no report data, credentials, security decisions, or target values are stored. Existing report layout preferences remain supported. Explicit Save/Load is required; free-form drag-and-drop, arbitrary resizing and shared departmental layouts remain outstanding.
- Native Cash Outlook waterfall: uses all five expected due buckets, validates each published cumulative net against the previous cumulative net and signed period movement; incomplete or inconsistent bridges do not render. Clearly identified as unpaid invoice exposure, not bank balance or IAS 7 cash flow. Collections Priority adds an unpaid-invoice amount chart with invoice references and native summary figures. Finance still uses the governed Financial Reporting Centre for statutory statements and ratios; no invented profit or cash metrics.
- HR recruitment stage distribution: uses the report's single grand-total row, verifies each of ten stage columns and counts, requires exact reconciliation to total applications. It is a current-stage distribution for the report cohort, not a historical conversion funnel. Attendance heatmap shows existing present/absent/leave counts per displayed employee, colour intensity is magnitude rather than performance, and zero/null remain distinct. The existing first-12-data-row chart limit is retained and disclosed.
- Personal KPI comparison gauge: users explicitly select an unambiguous nonnegative numeric published summary and enter a positive target in the same units. Actual/target percentage can exceed 100% while the arc is bounded; no inferred target or green/red success classification. Personal what-if only; not approved company budget, saved target or threshold management.
- CareMatrix pharmacy activity adds a count-based chart and native date filter support. EnergyOne adds Tank Measurement Status count distribution and Drilling Downtime Summary hours projection; production quantities retain native report access rather than summing mixed units. Existing authorised module pages and hub widgets remain. No new ProjectOne or Admin business calculation in this cycle.
- Permission correction in the framework's shared declarative summary engine: grouping and measure fields must be readable under the native permission engine before SQL aggregation. Existing row-scope and filter security remain intact. Actual role-based SQLite test verifies ordinary permitted counts work while grouping on hidden email and summing hidden credit limit are denied.
- Framework and six bundled app compatibility declarations updated to admit rc3; app business versions otherwise unchanged. No new DocTypes, no posting code changes, no duplicate accounting or inventory engine. Compiled Desk is unchanged and stale.

## Batches
21 Profitability and ratio dashboard: governed financial reporting link retained; full executive integration outstanding.
22 Cash and working capital: invoice-exposure bridge and collections chart implemented; statutory cash flow and working capital analysis outstanding.
23 Charts: waterfall, attendance heatmap and personal target gauge implemented in source; recruitment stage distribution, not conversion funnel.
24 Targets and thresholds: personal what-if only; approved target/threshold persistence and governance outstanding.
25 Admin/procurement: existing reports retained; advanced intelligence outstanding.
26 ProjectOne: existing reports retained; further native executive dashboard integration outstanding.
27 CareMatrix: pharmacy activity projection and date scope added; broader hospital intelligence outstanding.
28 EnergyOne: two additional projections; command dashboards outstanding.
29 Layout: per-account save/load, move buttons and width options; drag-and-drop and flexible resizing outstanding.
30 Targeted regression, preflight and packaging executed; production qualification outstanding.

## Executed checks
- Final SQLite run: tests/test_report_preferences.py, tests/test_reports.py, tests/test_app_hubs_metadata.py: 49 passed, 1 skipped. Includes actual role permission denial and private layout persistence/validation.
- Node: 20 prior executive tests + 11 new chart/layout cases + 3 new personal-target assertion groups = 34 groups; 18 visualisation, 8 navigation, 14 layout/formatting and 8 session-restoration groups. Total 82 Node cases/groups. Combined 131 passed cases/groups and 1 skipped Python test; not a full ecosystem regression.
- Four changed TS/TSX files transpiled without syntax diagnostics (not full typecheck). All six bundled app dependency specs admit rc3. Static release preflight zero errors/warnings; retired UI check passed. Archive integrity checked and unchanged files copied from the exact baseline. No browser acceptance, full React build, PostgreSQL test, or full application regression in this cycle.

## Release restrictions
The prerequisite checker reports missing psycopg, registry connectivity failure, no disposable PostgreSQL QA database, and no Chromium executable in the current environment. Do not deploy the stale compiled Desk with this candidate. Run `sh scripts/release_gate.sh` on provisioned isolated staging (not production database). Full React typechecking, browser testing, PostgreSQL concurrency, operational acceptance, and the remaining business and clinical qualification are still required.
