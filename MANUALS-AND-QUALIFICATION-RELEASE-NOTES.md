# Velora 1.20.0rc7 — Comprehensive Manuals and Qualification Handoff

**Status: source/staging candidate only. Not a qualified prebuilt production release.**

Baseline: Verified Desk Distribution Source. No feature expansion and no version increment. The financial posting/cancellation engine, application business controllers, permissions/workflow engines and React frontend source are unchanged. The only application hook change is the public static `app_guide` path; EnergyOne and PMSOne package data declarations include HTML. The framework tutorial and installation chapter have been updated. Wheel verification now requires all eight current manuals to match the source. Existing historical guides remain in the source; current runbook and current metadata take precedence.

## Documentation delivered

- Framework tutorial, updated existing-VPS installation runbook and seven in-product application guides.
- 1,165 application DocType definitions including child tables; 317 file-based application reports, plus 24 Governance code-backed catalogue entries. The framework's built-in definitions and notification/search capabilities are documented through the framework guide.
- User workflows, roles and permissions, fields, report filters, configuration, reconciliation, troubleshooting and acceptance checklists. Field/report references are source-derived, not an assurance that every transaction is qualified.
- Offline manual library (extract and open index.html). Static guide files are independently printable, searchable and self-contained. In-product routes: `/tutorial` and `/guide/<app>`.
- Deployment commands preserve the user's `/srv/velora` paths, service stop/start, pip install/force-reinstall, upgrade, app activation, list, uninstall, SSH tunnel and troubleshooting. Employee file path corrected from Finance to HR. No credentials, private host addresses or customer data are embedded. The exposed GitHub token must be revoked; private GitHub checkout should use interactive authentication or a read-only deploy key. Manual package deletion is not a routine step.

## Actual verification

See accompanying test results. Eight wheels built; wheel asset inspection verified 1,176 DocType JSONs (including framework built-ins), 317 reports, 119 JavaScript files, three PMSOne UI assets and all eight manuals. Static release preflight zero errors/warnings. All eight static HTML pages rendered in Chromium; the seven current app guides passed search and mobile-width checks. The original `file://` browser navigation was blocked by environment policy; the successful test loaded the HTML directly, and is not a live Desk browser test. Earlier targeted test groups are not added to the current count.

## Remaining production blockers

The actual full release gate stopped at prerequisites: unavailable npm registry, missing psycopg, and no dedicated disposable PostgreSQL QA database. Compiled Desk assets are historical; no new Desk manifest or prebuilt ZIP was created. Full frontend typecheck/build, live desktop/mobile Desk, full application and financial regression, PostgreSQL concurrency/performance, upgrade/recovery and production UAT remain required. Earlier PMSOne functional gaps remain subject to the existing release notes and acceptance tests. Do not interpret documentation completion or successful wheel packaging as production sign-off.

## Finalise on the connected QA host

From the extracted source, configure the prerequisites in `scripts/qualification_prerequisites.py` (disposable PostgreSQL `velora_qa_*` only, supported driver, Chromium and Node/npm). Run `bash scripts/release_gate.sh`. Only after it passes, verify the fresh manifest using `python3 scripts/desk_build_manifest.py verify` and generate the qualified ZIP with `python3 scripts/package_prebuilt_release.py --output ../Velora-rc7-Prebuilt-Desk.zip`. Review and sign off business acceptance and recovery results. The installer `--prebuilt-desk` refuses missing or stale assets. Never use a live customer database for the qualification gate.
