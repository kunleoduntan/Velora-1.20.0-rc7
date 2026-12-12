# Velora rc7 — verified prebuilt Desk distribution

## Status
Source and deployment-tool correction, based on Comprehensive Audit Corrections. Retains React 18, TypeScript, Vite, the npm lockfile, existing compiled historical Desk, all seven applications including PMSOne Alpha 16, and the existing ERP cancellation architecture. No new application functions or version increment. This archive **does not include a freshly compiled Desk**. Do not deploy its historical assets expecting the latest interface fixes.

## Corrected deployment process
Build on a dedicated, trusted connected build host (Node.js 22 LTS recommended, Python 3.10+). Extract the source into a clean directory. Do not copy workspace databases, credentials or local environment files into that directory.

For staging build and distribution:

```bash
bash scripts/build-desk.sh
python3 scripts/desk_build_manifest.py verify
python3 scripts/package_prebuilt_release.py --output ../Velora-rc7-Prebuilt-Desk.zip
```

The build script uses `npm ci --include=dev` and the existing package-lock.json, compiles native DocType-local TypeScript, typechecks and builds the React Desk, verifies the Vite asset manifest and publishes the matching compiled assets. The new Desk build manifest binds the exact frontend inputs, build scripts, native application UI scripts, and published assets. It is written only after the build succeeds. For an existing complete compatible cache, `VELORA_NPM_OFFLINE=1 bash scripts/build-desk.sh` is supported. A custom non-root `VELORA_ASSET_BASE` build remains possible but cannot be installed through the new prebuilt option. The packager excludes dependencies and generated build directories, rejects common private/runtime file patterns, checks ZIP CRCs and validates the extracted archive. Use only a clean source tree; this is not a general secrets scanner.

For production qualification, prepare the existing release-gate prerequisites including a fresh disposable PostgreSQL QA database and Chromium. Run:

```bash
bash scripts/release_gate.sh
python3 scripts/desk_build_manifest.py verify
python3 scripts/package_prebuilt_release.py --output ../Velora-rc7-Qualified-Desk.zip
```

Only run the packaging step after the gate completes successfully. Retain `qualification-output/` and the exact source archive as separate test evidence. The build manifest alone does not prove the release gate passed, does not authenticate the publisher, and is not a production certificate. Only distribute through a trusted channel and independently communicate the archive SHA-256 checksum.

After extracting the **successfully built** archive on the target staging server, use the normal backup and deployment procedure, preserving your existing hosting parameters. Preview the full local-source installation plan:

```bash
sudo bash deploy/install.sh --email YOUR_ADMIN_EMAIL --source "$PWD" --bundled-apps --prebuilt-desk --dry-run
```

After verifying the plan, take the appropriate backups and remove `--dry-run`. The new flag checks hashes before system changes, checks again after staging, skips Node/npm installation and compilation, and retains the existing installed/active Desk equality checks. Python/system dependencies may still require downloads; this is **not** a completely air-gapped installer. The default local-source build path is unchanged apart from recording the successful build. Installing Python application packages does not activate them for every company. Use production only after actual release qualification and acceptance. No production deployment was attempted here.

## Current verification
145 tests passed, one skipped (deployment, existing release gate, new manifest/packaging tests, dashboard and App Hub). New prebuilt packaging/installer dry-run tests use synthetic build assets; they prove integrity guards, not React compilation. Shell syntax checks passed. Static release preflight: zero errors and warnings. The real source without a fresh manifest was rejected by the prebuilt packager. All runtime, application, frontend and existing Desk files match the previous source archive byte-for-byte.

npm ping returned EAI_AGAIN registry.npmjs.org. The actual offline build failed with ENOTCACHED for yallist. No new Desk manifest was produced and no false prebuilt archive is supplied. Full browser, PostgreSQL, complete application regression, recovery and production acceptance remain outstanding. The new installer option does not change financial posting, cancellation, data migration, company permissions, visualisation logic or native application behaviour.
