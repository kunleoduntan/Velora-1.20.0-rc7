# Velora rc7 — qualification corrections

Status: **staging source only; production release blocked.** No framework or ERP business runtime, PMSOne, UI or app versions changed. Baseline: Velora-1.20.0-rc7-Integrated-Installation-Source.zip.

## Changes
- Added mandatory immutable-ledger acceptance tests for ordinary receipt cancellation and stock reconciliation cancellation on disposable data. Tests compare original rows and posting batches, check account reversal amounts/dimensions and stock quantity/value, and verify settlement/balance restoration. These are minimum acceptance checks, not comprehensive ERP-wide reversal certification.
- Formal release gate now executes these tests before npm installation/build, after prerequisites, and refuses to proceed when they fail. PostgreSQL qualification also includes these acceptance tests and the advance application/refund tests, using its existing disposable-database safety fixture.
- Added regression assertion for gate wiring. No existing compatibility tests removed or weakened.

## Actual verification
- 29 tests passed for backup, recovery monitoring, upgrade planning, qualification and installer gate logic.
- Two mandatory financial acceptance tests failed on SQLite as intended for the existing defective runtime: cancelling an ordinary receipt removed two original Account Ledger Records; cancelling stock reconciliation removed one original Stock Ledger Record. Zero balance after cancellation does not prove immutable history. The underlying financial defects remain open.
- Additional longer recovery/restore/upgrade runs exceeded the command timeout; no aggregate result claimed.
- npm registry check failed with EAI_AGAIN. PostgreSQL server/client and psycopg are unavailable here; no disposable QA DB configured. Fresh React build, browser, PostgreSQL, full restore/upgrade and all-app regression remain unqualified.

## Next correction (no new features)
Replace destructive account cancellation with exact linked append-only reversals, then inventory reversals with historical valuation preservation; update affected report/reconciliation semantics and test concurrency. Do not modify live ledgers by hand or deploy this archive to production. The acceptance gate is intentionally red until the underlying code is corrected. Credit notes, cash drops/payouts, atomic mixed tender, event billing, group reconciliation and dimension propagation remain open from prior handoff.

## Isolated staging commands
Run from the extracted source root.

```sh
env -u VELORA_TEST_PG_URL -u VELORA_ERP_TEST_PG_URL PYTHONPATH="$PWD:$PWD/apps/velora_erp:$PWD/apps/velora_erp/tests:$PWD/apps/velora_projectone" python -m pytest -q apps/velora_erp/tests/qualification_immutable_ledger.py
```

Full gate requires npm connectivity and dedicated empty PostgreSQL QA database (non-superuser owner, named velora_qa_*, psycopg driver and explicit consent). See baseline installation notes. Never use a customer database for destructive QA fixtures.

```sh
bash scripts/release_gate.sh
```

Do not interpret the source archive as a compiled or production-qualified installation.
