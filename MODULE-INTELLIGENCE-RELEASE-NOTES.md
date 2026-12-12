# Velora v1.20.0-rc2 — Comprehensive Module Intelligence

**Baseline:** exact rc1 integrated source. **Framework:** 1.20.0rc2 (PEP 440). **ERP:** 2.106.32. This is a source release candidate, not production-qualified. The previous compiled Desk is stale and must not be deployed with the new backend.

## Implemented
- Executive analysis area on dedicated module overview pages. Select up to four authorised registered reports, run on demand in sequence, see the native published summary cards and selected authoritative total cells (Trial Balance and Payroll Cost Analysis), filters, generation time, report notes and projected charts. Open the native report with applied date filters. Changing the selection or dates invalidates displayed results; asynchronous results are rejected if the authenticated lookup context changes. No fictitious data, separate accounting calculations, new DocTypes, or new reporting API.
- Explicit date-filter allowlist for native period reports; other reports keep their own default scope, clearly identified. Date ranges are validated (maximum 366 days). Optional previous equal-length period comparison for Headcount Analysis and Recruitment Pipeline published summaries, with matching report name, company, currency and measure definitions. No inferred comparisons of overlapping payroll periods, stock balance snapshots or independent rolling reports.
- Additional bar, chronological line and conditional donut charts. Donuts require a complete, nonnegative, unique-label, positive-total single-series partition; otherwise show signed bars. No subtotal double count; missing data breaks line segments; zero and negative values retained. Projections continue to show at most the first 12 data rows and disclose that subset. Not every report has a supported projection. Corrected actual CareMatrix report names. Finance links to existing governed Financial Reporting Centre for financial statements; no improvised profit, cash-flow or ratio figures.
- Expanded Administration native register counts/status widgets for requests, contracts, renewals, facilities work orders and vehicles, restricted to readable catalogue entries. Existing hub metrics and report availability remain the basis for industry applications.
- ERP correctness: shared decision-report invoice and master reads now use native permissions and deterministic pagination instead of permission overrides and silent 1,000-row truncation. HR shared reader paginates and enforces its existing explicit 5,000-row cap. Canonical financial reporting refuses row-restricted access to the raw whole-ledger aggregates; fixed-asset reconciliation requires full relevant source access and paginates register and account reads. Sales-margin report uses permission-aware paginated date-filtered invoices, checks parent/child fields, and uses realised delivery costs only where the delivery source is accessible; otherwise the existing labelled estimate/missing-cost logic remains. These are targeted safeguards, not a certification of every native report. Concurrent-posting snapshot consistency remains unqualified.
- Candidate compatibility: rc1's PEP 440 framework version was excluded by bundled applications' dependency ranges. The six bundled apps' hook and package constraints explicitly admit this candidate (upper bound 1.20.0rc2), while retaining their previous lower bounds. ERP version advances because its report source changed. Other app business versions are retained; their compatibility metadata is candidate-specific, not a separately released wheel. The next stable release will need explicit compatibility review; no broad claim of compatibility with future releases.

## Batch status
11 Finance: native Trial Balance totals/charts and Financial Reporting Centre link; full profit/ratio executive dashboard outstanding.
12 Cash outlook: native due-bucket summary/visualisation; not statutory cash flow or a full working capital dashboard.
13 HR: headcount, recruitment and attendance; selected previous-period comparisons.
14 Payroll: native cost and statutory deduction analysis, report-derived totals.
15 Admin: register/status widgets; further SLA and facility analysis outstanding.
16 Inventory/procurement: stock balance and period movement, supplier dependency; further supplier performance outstanding.
17 Sales: trends, margin and concentration, with cost-basis caveats.
18 Chart types: bars, line and guarded donut implemented; waterfall, heatmap and gauges outstanding.
19 Widget picking and supported date comparisons; saved/reorderable analytical layouts, universal cross-filtering and auto-refresh outstanding. Existing Dashboard Designer remains linked.
20 Targeted regression/preflight passed; complete integrated and production qualification outstanding.

## Executed evidence (distinct targeted tests/cases, across runs)
- 20 new executable executive-intelligence cases (final source).
- 18 existing visualisation, 8 automatic navigation, 14 report layout/formatting, 8 session restoration cases passed.
- 14 backend app-hub metadata/permission tests passed.
- 9 new ERP safety tests passed, including 2,101-row decision reader, denial propagation, HR 0/1,000/1,001/5,000/5,001-row simulated cases, canonical finance row restriction, hidden cost field rejection.
- 3 existing populated/empty decision-report tests passed; 8 existing HR, sales-margin and Trial Balance/Account Ledger tests passed. These runs preceded the final child-access guard refinement; final guard plus sales-margin test rerun: 10 passed (overlapping, not added to distinct count).
- Total 102 distinct targeted cases passed across the above runs. Six TS/TSX files transpiled without syntax diagnostics. Modified/new Python syntax checked. All six bundled app hook and package dependency specifications evaluated against rc2 successfully. Static release preflight: zero errors/warnings. Legacy UI check passed. Source ZIP integrity verified. No complete cross-application regression, live browser, PostgreSQL, or installed-wheel QA performed in this release.

## Deployment gate
The offline prerequisite checker reports missing psycopg, incomplete npm cache, no dedicated disposable PostgreSQL QA database and no Chromium executable in this environment. The old compiled Desk is byte-identical to rc1. Full TypeScript typecheck, React build and browser validation have not occurred. Run `sh scripts/release_gate.sh` on a provisioned isolated staging environment, not against production. Retain frozen QA2/rc1 as rollback source. Do not present this candidate as an installable production-certified build.
