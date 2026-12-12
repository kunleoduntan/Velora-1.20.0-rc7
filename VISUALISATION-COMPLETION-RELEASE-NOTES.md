# Velora v1.20.0-rc4 — Visualisation completion (continued batches 21–30)

Baseline: exact v1.20.0rc3 integrated archive. Framework version 1.20.0rc4 (PEP 440). VeloraERP 2.106.32, CareMatrix 2.7.2 and all other app business versions unchanged. Six app compatibility declarations updated. No new DocTypes or transaction/ledger code changed.

## Implemented in this cycle
- Finance Overview includes Governed Financial Statement Indicators. Users select an existing accessible financial reporting layout, set From/To/As-at and optional Budget Name, run the existing native statement endpoint, then select a returned statement column and up to eight published row cells. Exact source values, signed numbers and zero retained; no invented ratios, sums or inferred units. Layouts must exist and the existing server permission checks apply. Missing or ambiguous cells excluded. Formula outputs can have non-currency units. No independent cash flow or working capital calculation. Results from an outdated company/layout/filter request are discarded; previously loaded results are not shown under a changed signature. Selection of financial statement cells is not persisted. Existing native financial reporting centre remains available for full statement, dimensions, drill-down and export.
- Executive widget list now has a native HTML drag handle and drop targets for rearranging selected reports; existing accessible move buttons, normal/full width and account-level save/load are retained. Drag logic only reorders existing selected reports. This is list-order dragging, not a free-position canvas or arbitrary height/width sizing.
- CareMatrix Invoice Activity and Remittance Activity charts use native record counts, not financial totals; invoice currency is included in the row label. Their native period filters are explicitly enabled. CareMatrix remains independently installable. No changes to clinical or financial posting code.
- Added native charts for Stock Ageing (oldest days, item/warehouse labels), Quotation Comparison (lead days, item/supplier/quotation labels; RFQ selection remains required in native report), Operational Exception Severity, Operational Exception Status and Operational Downtime Summary (minutes). EnergyOne default report selection now includes the exception and downtime reports when authorised. Grouped chart labels preserve native section labels and exclude subtotals and grand totals. The existing first-12-row presentation cap remains disclosed; no summing across mixed units or currencies.

## Batches 21–30 closure status
21 Financial profitability/ratios: explicit governed statement KPI cells implemented; report layouts and valid row/column formulas must already exist. No dedicated prebuilt ratio pack.
22 Cash flow/working capital: native statement panel can run saved layouts including budget where configured; rc3 invoice exposure bridge retained. No new statutory cash flow or working capital engine.
23 Chart types: rc3 waterfall, heatmap, personal gauge and other chart logic retained; added native report projections and grouped labels. Historical funnel not implemented.
24 Targets: personal what-if comparison retained; approved targets and thresholds not implemented.
25 Administration/procurement: native quotation lead-time chart, existing admin analytics retained; deeper admin work outstanding.
26 ProjectOne: existing project reports and hub widgets retained; no new project profitability calculations.
27 CareMatrix: billing and remittance count projections; broader hospital analytics and clinical qualification remain outstanding.
28 EnergyOne: exception and downtime chart projections; command centre completion outstanding.
29 Dashboard layouts: drag-to-reorder, existing width selection and saved private layouts; arbitrary resizing and shared departmental dashboards outstanding.
30 Targeted regression, syntax/preflight and compatibility checks; production qualification blocked.

## Executed tests
- 22 passed: tests/test_financial_report_layouts.py, tests/test_financial_reporting_0_66_0.py, tests/test_report_preferences.py (repeated successfully; counted once).
- Node: 20 prior executive tests, 11 rc3 chart/layout cases, 3 personal target groups, 8 new rc4 groups; 18 visualisation, 14 report layout/formatting, 8 automatic navigation and 8 session restoration cases. 90 Node cases/groups, 112 combined targeted tests/groups. No new backend transaction tests in this cycle.
- Five changed/new TS/TSX files transpiled successfully using global TypeScript, not full React typecheck or build. Six app dependency constraints checked against rc4. Static release preflight zero errors/warnings. Archive verified against baseline for unchanged file contents.

## Release restrictions
The actual qualification prerequisite check reported missing psycopg, failed npm registry ping, no configured disposable PostgreSQL QA database and no Chromium executable. Compiled Desk remains unchanged and stale. Do not deploy the new source backend with the old compiled Desk. Execute `sh scripts/release_gate.sh` on provisioned isolated staging, not a production database. Full frontend build and browser interaction testing, PostgreSQL testing, full ecosystem regression and outstanding clinical/financial/operational qualification are not certified. This is a source development candidate, not a production installation bundle.
