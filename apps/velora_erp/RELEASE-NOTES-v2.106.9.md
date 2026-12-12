# Velora 1.19.12 / VeloraERP 2.106.9 — Outstanding issue closure, source release

Baseline: Velora 1.19.11 and bundled ERP 2.106.8. EnergyOne and other application business logic are unchanged. The approved App Hub appearance, theme, shortcut navigation and native report/Excel functionality are unchanged.

## Implemented
- Parent-owned metadata-driven inline child-table Link fetching. One active fetch per table; different tables can fetch independently. Save, Save & New and Submit are unavailable while header or child metadata fetches are pending. The active table is temporarily locked for editing, row movement, deletion and import. Collapsing a section does not abandon a form-owned read. Row object identity, selected value, ticket, company/user context and draft state are checked before applying a response. Reset/navigation invalidates requests. A changed row or failed read displays a reselect/retry message. These guards cover native generated forms; custom form components and app-specific asynchronous scripts require their own qualification.
- Row editor rejects cross-company responses and stale editor saves. Standalone grid fetches reject responses after unmount or scope changes; an Excel import is rejected when its original row set or scope changes.
- Automatic preview refresh defers until metadata Link fetches finish; manual stale-preview refresh is disabled during those reads. Existing loan opt-in automatic refresh remains unchanged. This does not enable automatic refresh for every server-backed preview.
- Floating-rate drawdown schedule preview uses the native treasury schedule engine with permission-checked submitted rate history. It refuses incomplete history rather than calculate from a silently restricted set. A privileged count is used only as a completeness guard; no hidden row values enter the result. Forecasts use recorded rates, not predictions of future floating rates. Existing rate amendment semantics are retained (zero rate changes are not supported by Facility Amendment).
- Explicit zero interest and zero grace in drawdown validation are preserved; missing values inherit the facility defaults. This matches the existing draft preview and avoids substituting a facility rate when an explicit zero was entered. Salary preview visibility checks now reference the actual Salary Structure `components` table.
- Release gate runs both framework and ERP backend test directories separately, and copies the newly built Desk bundle only after test/preflight success.

## Validation performed
- Link/search backend suite: 66 passed, 4 skipped (existing skips).
- Calculation preview and treasury suite: 17 passed, including populated SQLite zero-rate and floating-rate preview/save comparisons, no-write preview and incomplete-history denial.
- Node source-level tests: 6 child-fetch lifecycle scenarios, 8 existing reliability scenarios, 26 existing calculation scenarios passed (40 total).
- Six changed TS/TSX files transpiled without syntax diagnostics. Python compilation, financing client JS syntax, release gate shell syntax and static preflight (422 ERP JSON files; zero errors/warnings) passed.
- Added a grid component test for the pending UI state, but did not execute it because frontend dependencies could not be installed.

## Deployment qualification — NOT PRODUCTION READY
Online npm installation timed out in this environment. Offline npm install fails ENOTCACHED for yallist@3.1.1. The retained compiled Desk bundle is stale. Run `sh scripts/release_gate.sh` in an environment with npm registry access and the Python test dependencies. Only package the deployment wheel after it passes; perform browser UAT, PostgreSQL upgrade rehearsal and representative Link latency measurements. Full frontend typecheck, Vitest suite, complete Python suites and live PostgreSQL testing were not completed.

## Still outstanding
- Full browser and PostgreSQL Link field performance qualification; custom form and application-specific asynchronous scripts.
- Full payroll/statutory tax/multiple-loan recovery previews with explicit permission-safe data retrieval. Existing PayrollRun validation uses privileged reads, so it is not directly exposed as a preview endpoint.
- Interest accrual preview, component depreciation, lease modification, manufacturing and inventory costing previews, full field-computation descriptions and automatic refresh on remaining previews.
- Full deployment/regression qualification. No claim that all 937 Link fields have been live-tested or every ERP computational field is completed.
