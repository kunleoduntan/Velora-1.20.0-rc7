# Velora v1.19.35 — Installation source release

Release date: 2 December 2026

## Included applications
- Velora Framework 1.19.35
- VeloraERP 2.106.25
- EnergyOne 0.88.10
- Admin 1.9.3
- Governance 11.12.2
- ProjectOne 2.25.4

## Release highlights
- Updated company switcher and Company Administration source.
- Grouped sidebar navigation for framework and business functions.
- Financial exception investigation and delegated document access controls.
- Historical receivable ECL calculation enhancements and financial instrument measurement utilities.
- Existing accounting posting safeguards and Excel reporting retained.

## Validation and installation status
Focused SQLite regression: 43 tests passed (17 accounting and 26 tax). This is a source-installation release, not a certified production binary release. The included compiled Desk assets are inherited; rebuild from the locked frontend source before relying on the interface changes. Full production qualification is not certified. Advanced accounting development is frozen for this release.

## Installation
Extract into a new directory. Back up and verify restoration of existing databases and configuration before upgrading. Use an isolated staging environment first. From the extracted root, with the intended Python virtual environment activated:

```sh
python -m pip install '.[postgres,pdf]' ./apps/velora_erp ./apps/velora_projectone ./apps/velora_admin ./apps/velora_governance ./apps/energyone
```

For a fresh Desk build, run `sh scripts/build-desk.sh` before installing the framework package. This requires npm registry access. Follow the bundled deployment documentation for workspace creation, app registration and migration. Do not use the historical INSTALL-THIS-FIX.md commands for this release. Existing installations require a controlled upgrade, not a fresh workspace initialization.
