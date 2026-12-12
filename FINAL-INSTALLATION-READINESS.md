# Velora 1.20.0rc7 — integrated installation source handoff

Status: **source prepared for a controlled staging installation; NOT production certified.** The framework version remains 1.20.0rc7; PMSOne remains 1.0.0a16; ERP remains 2.106.33. This is corrective packaging and qualification, not feature expansion.

Baseline: Velora-1.20.0-rc7-PMSOne-a16-UI-Polish.zip. The frontend, PMSOne and ERP runtime sources and financial corrections are preserved exactly. This handoff modifies deployment/qualification tooling, a shared role catalogue helper and CareMatrix/EnergyOne role seeding only. All prior navigation, company-access, Shortcut Hub and PMSOne corrections are retained in source.

## What changed in this handoff
- Local full-source installer supports `--bundled-apps`: builds and verifies Desk before installing all seven bundled application Python packages in one resolver invocation; does not activate applications in any company. Remote package specs cannot use this option. Missing application folders are rejected before system package installation.
- Installer verifies that the actual workspace-selected Desk assets are identical to the freshly built assets, not merely that a Visualisation Centre marker exists. If a workspace `desk_path` or environment override selects old assets, deployment stops before its normal service-restart step. Resolve overrides deliberately; do not delete customer files blindly.
- Formal release gate includes PMSOne regression tests against the bundled ERP and ProjectOne. Wheel qualification includes PMSOne, validates its console JS/CSS and application hub metadata and provisions disposable companies using installed wheels.
- Fixed a CareMatrix installation transaction lock: role creation joins the existing company transaction. EnergyOne uses the same permission-checked helper and seeds its catalogue on installation as well as migration. Existing role descriptions, disabled states and local policy are preserved. Missing roles can be repaired on migration.
- Added deployment, role-transaction and qualification regression assertions.

## Completed verification in this handoff
- Framework/deployment/company access/role administration: 91 passed, 1 skipped.
- Targeted PMSOne regression: 12 passed.
- Static preflight: zero errors and warnings; no retired Frappe UI assets.
- All eight Python wheels built, installed and imported in an isolated target. Wheel metadata, 119 native JS files, 1,176 DocType JSON files, 317 report definitions and three PMSOne UI/hub assets matched source. Standalone PMSOne and all seven apps together provisioned in disposable SQLite companies; PMSOne, CareMatrix and EnergyOne role catalogues were verified. This diagnostic used the historical Desk, not a fresh React build.
- Earlier all-app smoke identified a CareMatrix role-seeding SQLite lock; the corrected final rerun passed without that failure.
- Full production gate is not passed. See FINAL-QUALIFICATION-RESULTS.txt and the wheel diagnostic JSON.

## Installation instructions (Ubuntu/Debian, staging first)
1. Preserve your existing Velora version and app sources, take a database/control-plane backup (`sudo velora backup --all` on a configured host), preserve the workspace configuration, secrets/master key and service settings, and verify recovery before changing any live installation. Do not overwrite newer customisations. If apps are installed from workspace checkouts instead of pip, reconcile those checkouts separately before upgrading; they can shadow installed wheels. Stop user activity during upgrades.
2. Extract the full source archive, enter `velora-1.20.0rc7` and run a dry-run of the local installer (substitute the actual administrator email and use the same root, port and other hosting parameters as your installation):
   ```bash
   sudo bash deploy/install.sh --dry-run --email YOUR_ADMIN_EMAIL --source "$PWD" --bundled-apps
   ```
3. On the staging server with access to npm and Python packages, Node.js 22 LTS recommended, run the same command without `--dry-run` after confirming the plan. The installer automatically builds the Desk from the locked source; a separate manual `build-desk.sh` is not needed if this path is used. Do not run direct `pip install .` from this archive to deploy the frontend, because the bundled historical assets do not contain the latest UI corrections. The installer may update system packages and service configuration; retain any hosting-specific flags and review the dry-run first. Do not use the installer on a live server until the staging build and required tests have passed.
   ```bash
   sudo bash deploy/install.sh --email YOUR_ADMIN_EMAIL --source "$PWD" --bundled-apps
   ```
4. Register PMSOne only for a selected hotel company, not for all companies. Substitute the actual authorised company code. Ensure its ERP and ProjectOne applications are already installed if financial integration is desired. This command is scoped to that company:
   ```bash
   sudo velora --company COMP-001 install-app pmsone --no-restart
   sudo velora --company COMP-001 migrate
   sudo systemctl restart velora
   ```
5. Verify actual installed app versions, active Desk asset hashes, correct company visibility, company isolation, shortcut grouping and new-tab behaviour, same-tab list New, exact linked-field return, and live visualisation loading. Refresh the browser after a successful restart. Record actual request latency and PostgreSQL pool utilisation under realistic load; no performance benchmark is claimed here.

## Mandatory release qualification
Run `scripts/release_gate.sh` on a suitable isolated QA environment after its prerequisites have been satisfied (including a dedicated empty PostgreSQL QA database named `velora_qa_*`, a non-superuser owner, `psycopg`, Node/npm, Playwright Chromium). The script requires `VELORA_ERP_TEST_PG_URL` and `VELORA_ALLOW_DISPOSABLE_DB_TESTS=YES`; NEVER supply a customer database. The gate includes frontend build, browser, backend, application, PostgreSQL and wheel-installation checks. Further workflow-level acceptance, production backup/recovery and migration tests are mandatory.

## Outstanding release blockers
- Fresh React build, full typecheck and frontend/browser qualification: blocked here by missing locked npm archives and registry DNS failure. Root npm cache lacks 146 of 165 required nonoptional archives; current execution user's cache lacks all 165 request-index entries. No lockfile downgrades or unverifiable substitute assets used. Historical compiled Desk retained solely for diagnostics/source compatibility. The installer requires successful fresh build before installation.
- PostgreSQL: no configured disposable QA database and psycopg missing here. Database concurrency, performance and immutable ledger gates not executed.
- ERP-wide original account and inventory ledger deletion on cancellation remains a critical unresolved dependency; only scoped advance application/refund reversals have been verified previously. Credit notes/changed-price corrections, cash drops/payouts, atomic mixed-tender checkout, event billing, group reconciliation and dimension propagation remain documented functional gaps. Do not authorise live financial processing.
- No full all-app transactional regression, upgrade, restore, browser or UAT certification in this handoff. Feature expansion stays closed; work remaining is corrective/qualification only.
