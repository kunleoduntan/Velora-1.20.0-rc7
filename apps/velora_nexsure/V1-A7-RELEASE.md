# NexSure 1.0.0a7 — release evidence

**NO-GO for production.** Based on Alpha 6 integrated source.

## Implemented
- Mid-term Return Premium: shared GL account is permitted when active ledger movements are attributable to verified original premium collections, prior submitted returns or completed pre-inception refunds. Unknown movements, duplicate credits, source mismatches and already applied target advances fail closed. The target policy must still have its wholly unapplied advance; no invented earned premium/IFRS measurement.
- Premium Note DocType: commercial original debit note for an approved unbound direct untaxed general motor NGN proposal, and credit note against an approved posted Return Premium. Native approval, source-derived amounts, one active note per type per policy, immutable approved terms and protected issued notes. No independent GL posting. Native register, management hub and dynamic branded print format.
- Four non-bank mappings remain centrally configured; bank selection flexible, defaults optional. No shared framework, ERP, frontend or npm modifications.

## Executed evidence
- Shared-account-only increment: 65 cases passed (45.20s).
- Final expanded suite: 65 cases passed (68.65s) across five SQLite configurations (standalone, ERP, estate, ERP+estate, integrated). Existing tests expanded with source-specific attribution, duplicate/approval checks, actual notes, print rendering, Excel and no duplicate posting. Initial metadata and test fixture errors were corrected (hub unit/description, explicit print setup, transaction scope).
- 88 metadata names passed against 1,664 distinct baseline names. Broker/custom apps not present cannot be qualified. Shared static preflight: 0 errors, 0 warnings. Existing Desk build integrity verified (42 assets); no new build.
- Targeted Chromium smoke was attempted but navigation to the local QA site returned ERR_BLOCKED_BY_ADMINISTRATOR. No browser qualification claimed. PostgreSQL driver and disposable QA server absent.

## Outstanding
- General source-allocation engine across all premium/settlement routes; pre-inception and return-payable controllers are not universally reconciled. Source scan performance/concurrency unqualified.
- Additional premium notes, incoming broker/agent notes and correction/reissue; actual broker/agent premium settlements and commission retention, VAT posting and recovery, coinsurance/reinsurance settlement.
- Full IFRS 17 measurement/posting/disclosures, regulatory and life assurance closure, product-specific routes.
- PostgreSQL, full browser, security, performance, upgrade/recovery and production qualification.

See cumulative User Manual and Features Document. All historical release notes remain historical.
