# Velora v1.19.32 — Legacy UI retirement (corrective-only release)

Baseline: v1.19.31. Framework v1.19.32; ProjectOne v2.25.4; Governance v11.12.2; EnergyOne v0.88.10. ERP v2.106.24 and Admin v1.9.3 unchanged. No new business DocTypes, accounting logic, workflows or features.

## Changes
- Physically deleted 43 obsolete frontend/page files: 14 ProjectOne, 19 Governance and 10 EnergyOne.
- Removed all ten obsolete ProjectOne frontend JS files (including the four declared Frappe-based hybrid page assets) and four obsolete Page JSON files. Keep only two native DocType financial components and their reduced shared stylesheet; no CSV dashboard export script remains in that retired asset set. Server analytics, permissions and reports remain intact.
- Deleted the five duplicate Frappe Governance page directories. Existing React GovernanceCentre remains the native frontend. Corrected the sustainability workspace route for new/existing workspaces and removed the unsupported manual shortcut. Existing packaged manual now uses /guide/velora_governance and the native hub source links to it. Static documentation remains.
- Deleted the EnergyOne docs/legacy-ui tree, including archived .js.txt and .css.txt files; native hubs and reports remain.
- Added scripts/check_no_legacy_ui.py to release gate. The scanner targets active app JavaScript/TypeScript/CSS and archived UI text extensions, and fails if retired page directories reappear. Backend compatibility Python code, print-format compatibility and frozen QA fixtures are outside this UI-only retirement; they are not represented as removed.
- Updated obsolete asset-presence tests to verify retirement, native metadata, guide delivery and workspace route migration. All 105 existing local JS assets retained byte-for-byte, no changes to accounting rules.

## Validation
- ProjectOne selected dashboard/host-adapter: 24 passed.
- Governance selected documentation, UI-retirement and report catalogue: 21 passed.
- EnergyOne hub tests: 4 passed.
- Combined SQLite migration and authenticated API test: 1 passed. All 103 form/list scripts and both native components + reduced stylesheet served; retired dashboard asset rejected (422, not declared); native Governance guide returned 200.
- Native script audit: 782 DocTypes, 89 form scripts, 14 list scripts, 2 components.
- Static preflight: zero errors/warnings. General source audit: zero reported issues, zero duplicate active DocTypes. Legacy UI scanner passed.
- Six Python wheels built offline, verified 105 local JS and 782 DocType JSON byte-for-byte against source; no retired UI assets in active app wheels; Governance manual packaged.
- Full regression not rerun; production React Desk is inherited, not rebuilt. Qualification prerequisite check remains blocked: psycopg missing, npm registry unreachable, disposable PostgreSQL QA not configured, Chromium unavailable. Run sh scripts/release_gate.sh on properly configured staging. This is a source candidate, not production certified.

## Upgrade caution
Install from a clean extracted source tree or replace the installed packages through normal package management rather than overlaying the old tree. Overlay extraction does not delete retired files. Back up the company databases and existing workspace configurations before upgrade; run normal migration. No database records are deleted by this UI cleanup. Historical EnergyOne maintenance migration guard remains. Existing user-created shortcuts elsewhere are not automatically rewritten. The Governance manual is reachable directly at /guide/velora_governance; the new hub guide link requires a rebuilt Desk. Old historical docs may describe retired pages. Backend Frappe imports and print compatibility are outside this specific cleanup and still need their own qualification where relevant.

## Removed files (exact manifest)
- `apps/energyone/docs/legacy-ui/energyone-automation-builder.js.txt`
- `apps/energyone/docs/legacy-ui/energyone-business-hubs.css.txt`
- `apps/energyone/docs/legacy-ui/energyone-operations.css.txt`
- `apps/energyone/docs/legacy-ui/energyone-operations.js.txt`
- `apps/energyone/docs/legacy-ui/energyone-report-grid-enhancements.css.txt`
- `apps/energyone/docs/legacy-ui/energyone-report-grid-enhancements.js.txt`
- `apps/energyone/docs/legacy-ui/energyone-runtime-intelligence.css.txt`
- `apps/energyone/docs/legacy-ui/energyone-runtime-intelligence.js.txt`
- `apps/energyone/docs/legacy-ui/page/energyone_business_hubs/energyone_business_hubs.js.txt`
- `apps/energyone/docs/legacy-ui/page/energyone_business_hubs/energyone_business_hubs.json`
- `apps/velora_governance/velora_governance/page/governance_automation_monitor/__init__.py`
- `apps/velora_governance/velora_governance/page/governance_automation_monitor/governance_automation_monitor.css`
- `apps/velora_governance/velora_governance/page/governance_automation_monitor/governance_automation_monitor.js`
- `apps/velora_governance/velora_governance/page/governance_automation_monitor/governance_automation_monitor.json`
- `apps/velora_governance/velora_governance/page/governance_exception_centre/__init__.py`
- `apps/velora_governance/velora_governance/page/governance_exception_centre/governance_exception_centre.css`
- `apps/velora_governance/velora_governance/page/governance_exception_centre/governance_exception_centre.js`
- `apps/velora_governance/velora_governance/page/governance_exception_centre/governance_exception_centre.json`
- `apps/velora_governance/velora_governance/page/governance_report_centre/__init__.py`
- `apps/velora_governance/velora_governance/page/governance_report_centre/governance_report_centre.js`
- `apps/velora_governance/velora_governance/page/governance_report_centre/governance_report_centre.json`
- `apps/velora_governance/velora_governance/page/governance_user_manual/__init__.py`
- `apps/velora_governance/velora_governance/page/governance_user_manual/governance_user_manual.css`
- `apps/velora_governance/velora_governance/page/governance_user_manual/governance_user_manual.js`
- `apps/velora_governance/velora_governance/page/governance_user_manual/governance_user_manual.json`
- `apps/velora_governance/velora_governance/page/sustainability_executive_dashboard/__init__.py`
- `apps/velora_governance/velora_governance/page/sustainability_executive_dashboard/sustainability_executive_dashboard.css`
- `apps/velora_governance/velora_governance/page/sustainability_executive_dashboard/sustainability_executive_dashboard.js`
- `apps/velora_governance/velora_governance/page/sustainability_executive_dashboard/sustainability_executive_dashboard.json`
- `apps/velora_projectone/velora_projectone/frontend/projectone-agile.js`
- `apps/velora_projectone/velora_projectone/frontend/projectone-capacity.js`
- `apps/velora_projectone/velora_projectone/frontend/projectone-dashboards.js`
- `apps/velora_projectone/velora_projectone/frontend/projectone-executive.js`
- `apps/velora_projectone/velora_projectone/frontend/projectone-finance.js`
- `apps/velora_projectone/velora_projectone/frontend/projectone-forms.js`
- `apps/velora_projectone/velora_projectone/frontend/projectone-programme-intelligence.js`
- `apps/velora_projectone/velora_projectone/frontend/projectone-resources.js`
- `apps/velora_projectone/velora_projectone/frontend/projectone-schedule.js`
- `apps/velora_projectone/velora_projectone/frontend/projectone-workbench.js`
- `apps/velora_projectone/velora_projectone/projectone/page/projectone_dashboards/projectone_dashboards.json`
- `apps/velora_projectone/velora_projectone/projectone/page/projectone_executive_workspace/projectone_executive_workspace.json`
- `apps/velora_projectone/velora_projectone/projectone/page/projectone_manager_workbench/projectone_manager_workbench.json`
- `apps/velora_projectone/velora_projectone/projectone/page/projectone_schedule_workspace/projectone_schedule_workspace.json`
