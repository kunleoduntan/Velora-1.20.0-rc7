# Velora 1.19.3 — Declarative App Hubs (source release)

Baseline: supplied Velora 1.19.2; ERP 2.106.2, ProjectOne 2.25.2, Admin and Governance versions unchanged.

- Installed applications may declare `app_hubs` in hooks.py; see docs/APP-HUB-METADATA.md.
- Namespaced IDs, validated groups, icons, colors and new_tab; no app-supplied arbitrary URLs.
- `/api/app-hubs` filters same-app named resources using the existing document/read and report-run permissions in the current company. Legacy `/api/app-extensions` remains asset-only and does not expose raw hub metadata.
- Native React App Hub and existing personalization render declarative hubs. Built-in hubs remain unchanged unless an installed declaration explicitly claims the same resource. Generic hubs cover unclaimed documents. New-tab shortcuts include current company ID and verify it against the signed-in user's active company list; the original hub stays open. Report routes use the existing ReportView and Excel export service.

Validation: 12 focused framework Python tests passed (hub metadata and existing extension runtime); transpilation syntax check on five changed/new TS/TSX modules passed; transpiled hub-selection and company-URL checks passed. With EnergyOne 0.88.4, VeloraERP and ProjectOne in a temporary SQLite site, registry load, schema migration, install/migrate hooks, authenticated hub API, restricted-role empty catalogue, native client script delivery and XLSX API smoke test passed. All 158 EnergyOne report definitions executed and exported via native engine on an empty migrated database; all workbooks readable. No production data, PostgreSQL, or browser E2E validation.

BUILD GATE: offline `npm ci` failed because yallist@3.1.1 is not cached. The previous v1.19.2 compiled Desk files are retained as historical baseline only; do not deploy the source as a completed UI upgrade. Run `sh scripts/build-desk.sh` (requires npm registry/dependencies), execute the frontend suite, then build and install a new framework wheel. Old prebuilt wheels are not included in the source delivery. No claim of production readiness.
