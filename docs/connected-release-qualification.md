# Final Velora qualification on a connected build host

This is the Consolidated Stabilisation source plus a manually triggered, isolated GitHub Actions release workflow. No business code, financial posting or cancellation engine, native application controller, existing React source, historical compiled Desk asset, or manual has been changed. The source version remains 1.20.0rc7.

## Recommended: GitHub Actions (no customer VPS access required)

1. Extract the complete source archive. Commit its contents, including the hidden `.github/workflows/qualify-release.yml` directory, to the correct trusted Velora repository/branch. Do not commit personal access tokens, database files, credentials or local workspace data. Use normal Git authentication or a read-only deploy key for installation. Review the changes before committing.
2. Ensure GitHub Actions is enabled for the repository. For a newly introduced manually triggered workflow, GitHub requires the workflow file to exist on the default branch for the workflow to be dispatchable. Select the intended trusted source ref when running it. Do not run unreviewed branches with release privileges.
3. In GitHub, open **Actions → Qualify Velora and build precompiled release → Run workflow**. Select the approved source branch and Python version matching the target environment (3.14 is the default).
4. The workflow installs the Python QA dependencies, Node.js 22 and Playwright Chromium. It starts an isolated PostgreSQL 17 service, creates a fresh database named `velora_qa_release` and a dedicated non-superuser owner with neither CREATEDB nor CREATEROLE privileges. No customer database credentials or VPS secrets are needed. The existing release gate uses `npm ci` with the checked-in lockfile, builds the current React Desk, runs frontend, backend, browser, financial and PostgreSQL tests, and validates all eight installed wheels. It must succeed before the workflow can package the prebuilt archive.
5. If the job is green, download the **Velora-qualified-prebuilt** artifact. It contains `Velora-rc7-Qualified-Prebuilt.zip`, its SHA-256 checksum and the source commit ID. The separate **Velora-qualification-evidence** artifact contains the gate log, status and generated test evidence. If the job fails, use the evidence to diagnose the actual failed test; no qualified installation archive is uploaded.
6. Extract the verified prebuilt ZIP on a staging server. The normal `deploy/install.sh --source "$PWD" --bundled-apps --prebuilt-desk` path validates the source/asset manifest before system changes, and skips Node/npm installation and compilation. Review the full required installer options and use `--dry-run` first. Back up existing databases before upgrading. Other system/Python dependencies may still require network access.

The PostgreSQL service account and password in the workflow are disposable CI-only values. The actual test owner password is random, masked and excluded from the release package. PostgreSQL test fixtures drop tables, so never supply a live database URL.

## Alternative: dedicated connected QA host

Use the existing documented qualification workflow on a disposable host with Python dependencies, Node 22, Chromium and a fresh `velora_qa_*` PostgreSQL database owned by a restricted QA role. Set `VELORA_ERP_TEST_PG_URL` with the explicit `postgresql+psycopg://` scheme and `VELORA_ALLOW_DISPOSABLE_DB_TESTS=YES`. Run:

```bash
bash scripts/release_gate.sh && \
python3 scripts/package_prebuilt_release.py --output ../Velora-rc7-Qualified-Prebuilt.zip
```

Do not bypass the release gate or create a manifest for historical assets. A standalone build manifest establishes asset integrity, not complete release qualification. A green CI gate is evidence for the test suite and source ref actually exercised, not a guarantee that all possible operational defects are absent.

## Current local execution evidence

The actual release gate was executed in the isolated local environment and stopped before database operations. All 26 focused qualification, installer and prebuilt-distribution tests passed. Online npm ping returned `EAI_AGAIN`; all 165 nonoptional archive URLs were absent from the offline request-cache index and the actual offline build failed `ENOTCACHED`. PostgreSQL server and psycopg were absent; apt could not resolve `deb.debian.org`, and Python dependency installation failed. No fresh React build, hosted CI run, or new PostgreSQL execution is asserted. The user's successful prior PostgreSQL installation remains useful but is not a fresh qualification of this exact source.
