#!/bin/sh
# NexEstate is a development alpha: run its tests, then fail closed until the outstanding functionality is qualified.
set -eu
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
env -u VELORA_TEST_PG_URL -u VELORA_ERP_TEST_PG_URL VELORA_CHART=blank PYTHONPATH="$ROOT:$(printf "$ROOT/%s:" apps/*)$ROOT/apps/velora_erp/tests" python -m pytest -q -p no:cacheprovider apps/nexestate/tests
printf '%s\n' 'BLOCKED: NexEstate 0.1.0a6 is a tested development alpha. Financial, instalment, handover, automation and portal features are tested on SQLite and PostgreSQL, but the remaining staged operational DocTypes, Desk portal screens and a full release qualification are outstanding. Do not release as v1.0.0.' >&2
exit 1
