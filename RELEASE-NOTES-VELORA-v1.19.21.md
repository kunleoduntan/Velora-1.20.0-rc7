# Velora 1.19.21 / ERP 2.106.18 — Financial Control Centre

Baseline: complete 1.19.20 / 2.106.17 source. This focused release adds urgent reconciliation and evidence-based reporting, not a separate accounting engine.

## Changes
- Administrator-only native Desk Financial Control Centre, linked from Finance and Accounting Documents hubs, with on-demand reconciliation, latest captured counts, unresolved-case count and new-tab links to native reports. Existing theme, list, form and report renderers retained.
- GET /api/erp/financial-control/summary and POST /api/erp/financial-control/run reuse the existing reconciliation engine and exception lifecycle. Manual runs work with scheduled automation disabled; each captures a separate immutable snapshot. Scheduled daily first-success evidence remains intact. Empty scans fail without changing evidence or cases. Existing 20,000 observation limit remains.
- Snapshot scan_mode and requested_by metadata; old snapshots remain readable with legacy labels. Readiness selects most recent capture time rather than just scan date.
- Snapshot history supports control-area and status filtering. Report output and native Excel/Print actions refer to captured immutable evidence, not a fresh accounting calculation. No postings, adjustments, or automatic closing introduced.
- Native company context retained on new report tabs; protected backend endpoints and reports remain Administrator-only because of sensitive payroll and finance evidence.

## Validation
- 8 focused Python tests passed (reconciliation monitor and history suites), including manual capture while scheduling disabled, distinct scheduled and manual evidence, latest snapshot selection, case resolution, scope/status filters, empty scan rejection, access restrictions and Excel export.
- TypeScript syntax transpilation passed for the five changed frontend modules; no full typecheck or browser test.
- Release preflight: 432 JSON files, zero errors/warnings. Both source archives tested for integrity.
- Offline npm ci failed: yallist@3.1.1 not cached. Compiled Desk bundle remains from earlier release, NOT updated. Build with registry access using scripts/release_gate.sh, migrate company databases for new metadata fields, and validate browser, permissions and PostgreSQL transaction isolation/concurrency before production deployment. Native Print action is present in existing report renderer but browser output not tested here.

## Outstanding
Delegated finance-officer access, exception assignments/acknowledgement/escalation, bank processor adoption of existing vouchers, unapplied settlements, statutory reconciliation, advanced coding, multi-offset bank allocations, FX differences, IFRS 9 effective interest, full posting authority audit, and full deployment qualification are not completed by this release. Manufacturing excluded; EnergyOne unchanged.
