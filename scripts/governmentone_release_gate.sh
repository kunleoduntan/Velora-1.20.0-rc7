#!/bin/sh
# Fail closed until the outstanding GovernmentOne functionality is implemented and qualified.
set -eu
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
env -u VELORA_TEST_PG_URL -u VELORA_ERP_TEST_PG_URL PYTHONPATH="$ROOT:$ROOT/apps/velora_erp:$ROOT/apps/velora_projectone:$ROOT/apps/velora_governmentone" python -m pytest -q -p no:cacheprovider apps/velora_governmentone/tests
printf '%s\n' 'BLOCKED: Supported linked financial paths implemented; wider procurement, payment, revenue and treasury coverage, remaining operational modules, full IPSAS/consolidation, granular security and custom charts require completion.' >&2
printf '%s\n' 'Production qualification also requires PostgreSQL, security, browser, migration and recovery evidence. Do not release as v1.0.0.' >&2
exit 1
