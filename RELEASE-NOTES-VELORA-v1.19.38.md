# Velora Framework v1.19.38 — Universal Report Experience

## Baseline and scope
Built from the actual v1.19.37 Document Types integrated source archive. Includes its VeloraERP v2.106.27 inventory reports and bundled application sources unchanged. This is a report-focused source candidate; it does not include or certify the unbundled subsequent integrated script-management work described in the conversation. Merge that work separately if a newer script-management baseline exists. No ERP posting logic or report calculations changed. No new DocTypes, workflow engines, company fields, or per-app report implementations.

## Implemented
- Shared `frontend/src/reportLayout.ts` and `ReportSheet.tsx` for registered and ad-hoc reports: searchable Pick Columns, select all, reset, manual show/hide, hide blank columns by default. Null, missing, empty and whitespace-only values are blank; 0 and false are not. Examine the full returned result including total rows, not just visible/searched rows. No-data results retain the column definitions. Preserve first column (hierarchical labels), common financial fields and additive total columns by default. Explicit manual choices override automatic suppression except the first column.
- Per-user, active-company and report preferences in browser localStorage: visibility, order, widths, blank-column preference, first-column freeze. Saved ad-hoc report IDs or ad-hoc definition signatures distinguish layouts. No server-side sync or cross-device preferences. New columns follow defaults. Reset restores default ordering and automatic widths.
- Excel-style resize; drag/drop or up/down controls reorder columns after the first; first-column freeze is optional. Sticky header in bounded report scroll area, compact 12px table, 26px minimum-like data row height, 30px header, no default wrapping, 29px filter controls, responsive grid, collapsible filters, full-screen toggle, row search, expand/collapse indented groups. Row search displays matching data rows only; it never recalculates totals. Group folding retains original subtotal and grand total rows at the visible levels.
- Existing report engine and permissions retained. Registered and ad-hoc Excel endpoints accept optional `columns` in the request; validate against the authorized server-generated columns, reject empty/unknown/duplicate fields and attempts to move/remove the first column. Preserve original row indices, grouping and Excel formula references. Export log records selection. Full export remains backward compatible. Visible-column Excel exports all rows matching last executed filters/spec, not merely searched or expanded rows; summary and headings are retained. Full ad-hoc export retains pre-existing behavior of exporting current definition. This is presentation, not field-level access control.
- Print uses visible screen layout; print CSS removes tools and viewport limits. No claim of browser print qualification.

## Validation executed
- `pytest -q tests/test_reports.py tests/test_saved_reports.py`: 64 passed, 1 skipped.
- `pytest -q tests/test_financial_report_layouts.py tests/test_financial_reporting_0_66_0.py`: 17 passed.
- `NODE_PATH=$(npm root -g) node scripts/test-report-layout.cjs`: 11 passed. Includes null/zero/false, late populated column, manual override, empty result, ordering, corrupt preferences, group folding, unchanged source result.
- TypeScript transpile syntax diagnostics: six modified/new TS/TSX files passed. Added React component regression test; not executed.
- AST parsing: 2,688 Python files. JSON parsing: 1,099 files. All passed.
- SQLite API test validates selected column export with correct cached 650 total and formula, denied unauthorized export, validation errors, audit trail. Ad-hoc export tested separately.

## Qualification boundary / remaining
- npm offline install failed with ENOTCACHED for yallist 3.1.1; registry host could not resolve. Full type-check, React build, Vitest suite, browser and print behavior are NOT verified. Bundled `velora/desk` is retained from baseline and does not contain new interface. Do not deploy stale compiled assets as if they implement the changes.
- On a provisioned staging machine run `sh scripts/build-desk.sh` and `sh scripts/release_gate.sh` (requires disposable test PostgreSQL environment and browser prerequisites). Run frontend `npm test` and typecheck. Verify filters, pick columns, local preference isolation, zero values, groups, print and Excel using populated ERP and industry app reports.
- Custom multiple-column freezing, generic source-document drill-down (report row source metadata needed), server-synced report preferences, full cross-app and PostgreSQL qualification outstanding. Custom industry dashboards or financial-layout-specific viewers not using ReportSheet are not automatically converted.
- The prior integrated script-management enhancement was not available as a finished source archive in the current baseline and is not claimed as complete. This release is based on v1.19.37, not an assumed later script release.
- No production approval. Source candidate only.
