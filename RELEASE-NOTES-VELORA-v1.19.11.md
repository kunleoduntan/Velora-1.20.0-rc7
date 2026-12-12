# Velora Framework 1.19.11 / VeloraERP 2.106.8 — stabilization source release

Baseline: framework 1.19.10 and bundled ERP 2.106.7. Other bundled applications and EnergyOne are unchanged. The approved App Hub design and existing report/export features are unchanged.

## Changes
- Native preview helper adds a refresh action for stale successful previews, checks company/session context before applying responses, and invalidates outstanding requests on form reset/unmount. Explicitly enabled previews can refresh after an edit without continuously retrying the same failed inputs.
- Employee Loan repayment schedule is the first automatic-preview consumer. A successful explicit preview enables a 500 ms debounced refresh on subsequent draft edits. No automatic posting or saving. Other server-backed previews still use explicit actions.
- Form save waits for outstanding metadata-driven header Link fetches; outstanding header responses are invalidated on successful save, reset and navigation. This is not a complete guard for child-table fetches.
- Link lookup cache keys preserve query case; read-only transitions cancel lookups, unmount invalidates responses, and selection checks current scope.
- Release gate installs locked npm dependencies and uses the local npm scripts. Preflight validates JSON syntax for all ERP JSON and applies DocType shape/name checks only to DocType metadata, avoiding false failures for hub catalogues and reports.

## Validation
19 focused Python tests passed (Link reliability, Link pick, row-scope search, calculation previews). Existing 26 JavaScript calculation scenarios and 8 reliability scenarios passed. Four modified TypeScript/TSX modules transpile without syntax diagnostics. Employee Loan JavaScript syntax and static release preflight passed. These are source-level tests, not browser tests.

## Build and deployment gate — NOT PRODUCTION QUALIFIED
`npm ci --offline --no-audit --no-fund` failed with ENOTCACHED for yallist@3.1.1. Existing compiled Desk assets are retained from baseline and are stale relative to these source changes. Run `sh scripts/release_gate.sh` in an environment with npm access and configured Python test dependencies; rebuild and package only after passing. Full typecheck, frontend test runner, browser UAT, PostgreSQL performance and upgrade rehearsal have not been run. Do not represent this as a finished deployable release.

## Remaining
Full Link field browser and PostgreSQL latency qualification; robust pending child-row fetch coordination; statutory payroll/tax and multiple loan recovery previews; floating-rate treasury, component depreciation, lease modifications, manufacturing/costing and complete field-level computation coverage. No claims of full ERP-wide completion or perfect operation.
