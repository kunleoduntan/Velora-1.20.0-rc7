# Velora 1.19.13 / ERP 2.106.10 — calculation closure phase 2

## Baseline and UI
- Built from Velora 1.19.12 / ERP 2.106.9 source supplied in the preceding release.
- Existing native form, list, table, App Hub, theme, report and Excel renderers are unchanged. The user's screenshot layout is the baseline. No separate frontend engine was introduced.

## Source changes
- Depreciation previews now cover financial-book component accounting and separate tax/management book balances, with explicitly selected book and permission-checked source data. Component calculations are shared with save validation. A zero component carrying balance is no longer replaced with original cost in the modified calculation and update paths. Periods before component depreciation begins are rejected.
- Lease modification preview shares the existing remeasurement calculation with the save controller. Scope reductions/shortening are still excluded by that controller; the preview is for its supported non-scope changes and term extensions.
- Asset revaluation preview returns current carrying amount and movement, after the depreciation-currentness check. Posting account and reserve treatment are validated by the controller; this is not a full posting simulation.
- Interest accrual preview uses the treasury accrual engine and readable submitted drawdown/repayment/rate history. Incomplete, restricted or oversized history is rejected rather than calculating a partial balance. Output is in transaction currency; exchange rates and approvals remain save-time validation.
- Stock revaluation preview reads the actual current ledger quantity and value and shares the controller's calculation. It rejects duplicate stock keys and incomplete ledger permission. Old calculated quantities and amounts clear when the row's stock key changes. This is a current balance, not a historical as-of valuation. Reconciliation ledger reads also validate relevant master field permissions.
- Loan recovery pro-rata rounding now uses deterministic largest-remainder cents, protecting the aggregate recovery cap and avoiding negative final allocations. Actual annual loan rate is supplied to the existing highest-interest-first ranking.
- Native DocType-local script previews use the existing API and form controls. After an initial explicit calculation, automatic refresh is enabled for lease modification, asset revaluation, and interest accrual. Depreciation and stock valuation remain explicit previews. The existing Employee Loan auto-refresh remains.
- 16 calculation field descriptions added/updated, covering depreciation, lease remeasurement, revaluation, accrual and stock valuation.
- Release gate additionally executes the existing native form, Link and child-fetch JavaScript regression scripts before publication.

## Verification performed
- Final focused Python suite (calculation previews, asset actions, depreciation, payroll recovery and Link reliability/picking): 56 passed.
- Earlier focused integration run: 16 passed, 11 deselected (including component depreciation, tax book, lease modification and interest accrual preview/save parity).
- Stock and recovery follow-up: 10 passed, 14 deselected (includes actual FIFO stock revaluation preview/save parity, stock reconciliation and unauthorized preview rejection). Test counts overlap; do not sum as a distinct total.
- JavaScript: 27 form scenarios, 8 Link/preview reliability scenarios, 6 child-fetch scenarios. 85 ERP JS files syntax-checked. Python compilation and 422 JSON static preflight passed with zero errors/warnings.
- These are local SQLite and isolated JS tests, not browser or production PostgreSQL certification.

## Outstanding / blockers
- Production React assets are retained from baseline and are NOT rebuilt. Offline `npm ci` still fails on uncached yallist@3.1.1. Run `sh scripts/release_gate.sh` with locked npm dependencies available, then build and qualify the deployable distribution. Full browser E2E and PostgreSQL performance/concurrency/upgrade rehearsal are not done.
- Full Payroll Run context (PAYE/statutory deductions, approved inputs, actual multi-loan allocation UI), manufacturing and production costing, stock issue/FIFO costing previews, remaining calculation explanation coverage and automatic refresh still require work. No claim of universal form/Link performance or final production readiness.
- The accounting changes are limited to existing supported calculation paths. No new approval workflow, no new company fields, no automatic posting, no new CSV exports.
