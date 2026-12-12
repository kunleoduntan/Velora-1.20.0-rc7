#!/bin/sh
# Release gate: refuses to package a release whose Desk bundle is stale or whose tests fail.
# Usage: scripts/release_gate.sh   (run from anywhere; needs node, python venv with pytest active)
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
mkdir -p "$ROOT/qualification-output"
STATUS="$ROOT/qualification-output/release-gate-status.txt"
rm -f "$ROOT/desk-build-manifest.json"
STAGE=prerequisites
printf 'RUNNING: %s\n' "$STAGE" > "$STATUS"
trap 'rc=$?; if [ "$rc" -ne 0 ]; then printf "FAILED: %s (exit %s)\n" "$STAGE" "$rc" > "$STATUS"; fi' EXIT
# A failed gate is never evidence of a production-qualified build.
echo "== prerequisite checks (non-destructive)"
if [ -z "${CHROMIUM_PATH:-}" ] && command -v chromium >/dev/null 2>&1; then
    CHROMIUM_PATH="$(command -v chromium)"; export CHROMIUM_PATH
fi
python scripts/qualification_prerequisites.py
STAGE=cancellation-contract-acceptance
# Verify active removal and protected audit evidence using disposable transactions.
env -u VELORA_TEST_PG_URL -u VELORA_ERP_TEST_PG_URL PYTHONPATH="$ROOT:$ROOT/apps/velora_erp:$ROOT/apps/velora_erp/tests:$ROOT/apps/velora_projectone" python -m pytest -q -p no:cacheprovider apps/velora_erp/tests/qualification_cancellation_contract.py
cd "$ROOT/frontend"
STAGE=npm-install
echo "== dependency install (locked)"; if [ "${VELORA_NPM_OFFLINE:-0}" = 1 ]; then npm ci --offline --include=dev --no-audit --no-fund; else npm ci --include=dev --no-audit --no-fund --fetch-retries=2 --fetch-timeout=60000; fi
STAGE=doctype-typescript
(cd "$ROOT" && NODE_PATH="$ROOT/frontend/node_modules" node scripts/compile-doctype-scripts.cjs)
STAGE=typecheck
echo "== 1/5 type check";      npm run typecheck
STAGE=frontend-tests
echo "== 2/5 frontend tests";  npm test
STAGE=production-build
echo "== 3/5 build desk";      npm run build
cd "$ROOT"
python scripts/verify_visual_desk.py frontend/dist
STAGE=native-js-tests
echo "== native form, Link and child-fetch regressions"
NODE_PATH="$ROOT/frontend/node_modules" node scripts/test-erp-form-previews.cjs
NODE_PATH="$ROOT/frontend/node_modules" node scripts/test-link-reliability.cjs
NODE_PATH="$ROOT/frontend/node_modules" node scripts/test-child-fetch.cjs
NODE_PATH="$ROOT/frontend/node_modules" node scripts/test-integrated-form-previews.cjs
NODE_PATH="$ROOT/frontend/node_modules" node scripts/test-script-isolation.cjs
NODE_PATH="$ROOT/frontend/node_modules" node scripts/test-doctype-typescript.cjs
NODE_PATH="$ROOT/frontend/node_modules" node scripts/test-report-layout.cjs
NODE_PATH="$ROOT/frontend/node_modules" node scripts/test-automatic-doctype-navigation.cjs
NODE_PATH="$ROOT/frontend/node_modules" node scripts/test-session-restore.cjs
NODE_PATH="$ROOT/frontend/node_modules" node scripts/test-visualisation.cjs
NODE_PATH="$ROOT/frontend/node_modules" node scripts/test-dashboard-projection.cjs
NODE_PATH="$ROOT/frontend/node_modules" node scripts/test-executive-intelligence.cjs
node scripts/audit-native-scripts.cjs
node apps/energyone/tests/test_energyone_calculations.js
STAGE=backend-tests
echo "== 4/5 backend tests"
env -u VELORA_TEST_PG_URL -u VELORA_ERP_TEST_PG_URL PYTHONPATH="$ROOT:$ROOT/apps/velora_erp:$ROOT/tests/fixtures/legacy_apps/velora_accounts:$ROOT/tests/fixtures/legacy_apps/velora_demo:$ROOT/apps/velora_erp/tests:$ROOT/apps/velora_projectone:$ROOT/apps/velora_admin:$ROOT/apps/velora_governance" python -m pytest -q -p no:cacheprovider
env -u VELORA_TEST_PG_URL -u VELORA_ERP_TEST_PG_URL PYTHONPATH="$ROOT:$ROOT/apps/velora_erp:$ROOT/tests/fixtures/legacy_apps/velora_accounts:$ROOT/tests/fixtures/legacy_apps/velora_demo:$ROOT/apps/velora_erp/tests:$ROOT/apps/velora_projectone:$ROOT/apps/velora_admin:$ROOT/apps/velora_governance" python -m pytest -q -p no:cacheprovider apps/velora_erp/tests
# Separate processes prevent app fixtures and modules named conftest/test_* colliding.
for APP in velora_admin velora_governance velora_projectone; do
    STAGE="backend-tests-$APP"
    env -u VELORA_TEST_PG_URL -u VELORA_ERP_TEST_PG_URL PYTHONPATH="$ROOT:$ROOT/apps/velora_erp:$ROOT/tests/fixtures/legacy_apps/velora_accounts:$ROOT/tests/fixtures/legacy_apps/velora_demo:$ROOT/apps/velora_erp/tests:$ROOT/apps/velora_projectone:$ROOT/apps/velora_admin:$ROOT/apps/velora_governance" python -m pytest -q -p no:cacheprovider "apps/$APP/tests"
done
STAGE=energyone-integration
ENERGY_PATH="$ROOT:$ROOT/apps/velora_erp:$ROOT/apps/velora_erp/tests:$ROOT/apps/velora_projectone:$ROOT/apps/velora_admin:$ROOT/apps/velora_governance:$ROOT/apps/energyone"
env -u VELORA_TEST_PG_URL -u VELORA_ERP_TEST_PG_URL PYTHONPATH="$ENERGY_PATH" python -m pytest -q -p no:cacheprovider apps/energyone/tests
PYTHONPATH="$ENERGY_PATH" python apps/energyone/tests/qualify_all_reports.py
PYTHONPATH="$ENERGY_PATH" python apps/energyone/tests/qualify_native_hub_overview.py
STAGE=carematrix-integration
# Run from the app root: its tests package and native JS paths are app-relative.
(cd "$ROOT/apps/carematrix" && env -u VELORA_TEST_PG_URL -u VELORA_ERP_TEST_PG_URL PYTHONPATH="$ROOT:$ROOT/apps/carematrix:$ROOT/apps/velora_erp:$ROOT/apps/velora_projectone" python -m pytest -q -p no:cacheprovider tests)
STAGE=pmsone-integration
# PMSOne must qualify against the same native ERP source, not a previously installed package.
env -u VELORA_TEST_PG_URL -u VELORA_ERP_TEST_PG_URL PYTHONPATH="$ROOT:$ROOT/apps/pmsone:$ROOT/apps/velora_erp:$ROOT/apps/velora_projectone:$ROOT/apps/velora_erp/tests" python -m pytest -q -p no:cacheprovider apps/pmsone/tests
STAGE=static-preflight
python scripts/check_no_legacy_ui.py
python scripts/release_preflight.py
PYTHONPATH="$ROOT:$ROOT/apps/velora_erp:$ROOT/apps/velora_projectone:$ROOT/apps/velora_admin:$ROOT/apps/velora_governance:$ROOT/apps/energyone:$ROOT/apps/carematrix:$ROOT/apps/pmsone" python scripts/audit_wiring.py
python scripts/general_source_audit.py > "$ROOT/qualification-output/general-source-audit.json"
STAGE=browser-print-excel
echo "== browser, printing and Excel qualification (fresh build, isolated SQLite)"
PYTHONPATH="$ROOT:$ROOT/apps/velora_erp:$ROOT/apps/velora_erp/tests:$ROOT/apps/velora_projectone:$ROOT/tests/fixtures/legacy_apps/velora_accounts:$ROOT/tests/fixtures/legacy_apps/velora_demo" python scripts/browser_qualification.py --output "$ROOT/qualification-output"
PYTHONPATH="$ROOT" python scripts/browser_session_qualification.py --output "$ROOT/qualification-output"
STAGE=postgresql
echo "== PostgreSQL qualification (disposable database only)"
python scripts/qualify_postgres.py
STAGE=desk-publication
echo "== 5/5 publish verified desk bundle"
python scripts/publish_qualified_desk.py
STAGE=wheel-installation
echo "== build and verify application wheels, clean SQLite installation smoke"
python scripts/qualify_installation.py --output "$ROOT/qualification-output"
STAGE=desk-build-integrity
if [ "${VELORA_ASSET_BASE:-/}" = / ]; then
    python scripts/desk_build_manifest.py record
else
    echo "Custom asset base: prebuilt installer manifest not produced."
fi
printf "PASSED: all release gates\n" > "$STATUS"
echo "RELEASE GATE PASSED"
