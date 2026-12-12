# Velora rc7 — Consolidated Stabilisation

## Release scope
Baseline: Velora-1.20.0-rc7-Manuals-and-Qualification-Source.zip. The user reports a successful previous PostgreSQL installation. This release does not independently qualify that server or assert PostgreSQL concurrency for the new source. No version increment or feature expansion.

## Corrective implementation
- Validate company-copy selections and export the source before provisioning a destination. Invalid input, unknown sections and missing source DocTypes must not leave a new company behind. Apply selected setup sections and explicit master records/settings in one destination database transaction; existing failed-copy cleanup remains.
- Isolate synthetic chart-of-accounts fixtures from the newer standard chart seed: shared cash and document-flow fixtures, CareMatrix environment, company duplication test. Production account types, account uniqueness, seeded chart and financial posting/cancellation code remain unchanged.
- Five regression scenarios cover invalid copy selectors and source export failures; existing successful and failed-copy tests still pass.
- All seven business application runtime trees, React source, built historical Desk and eight manuals are byte-for-byte preserved. Only one framework runtime file and four test files changed.

## Verification
Full application suites: ProjectOne 276, Admin 69, PMSOne 68, EnergyOne 53. Governance 201 initial passes and the formerly failed case passed on the corrected 9-test rerun (202 distinct passes across runs, not one clean full run). Framework focused final 105, CareMatrix integration 27, ERP document flow/inventory/advance 29 and cash/cancellation 12. A separate 11-test ERP acceptance group also passed; groups overlap. All 12 standalone frontend logic scripts passed. All eight Python wheels built, installed, and matched 1,176 DocType definitions, 317 reports, 119 native JS files, three PMSOne UI assets and eight manuals. Disposable SQLite standalone PMSOne and all-app integrated provisioning passed. Static source audit and release preflight passed. See the accompanying actual test log.

## Deployment
Use this integrated source in place of the Manuals and Qualification archive. The previously supplied framework installation manual remains applicable. The source still ships historical compiled Desk assets; no newly compiled React or production-certified prebuilt archive is claimed. The previous PostgreSQL deployment is user-reported evidence, not a replacement for release-specific tests. This environment has no complete locked npm cache or npm DNS connectivity, and lacks a disposable PostgreSQL QA setup. Do not use live customer databases for destructive qualification fixtures.

On a connected QA host with the supported disposable PostgreSQL QA configuration, run the existing release gate and package in one fail-closed sequence:

```bash
bash scripts/release_gate.sh && python3 scripts/package_prebuilt_release.py --output ../Velora-rc7-Qualified-Prebuilt.zip
```

The second command only executes if the full release gate exits successfully. The existing scripts verify compiled assets, source fingerprints, packaging and test results. Do not distribute a source archive as a newly compiled prebuilt Desk.
