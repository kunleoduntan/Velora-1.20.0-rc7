# NexSure 1.0.0a1 — final-scope development candidate
Target: NexSure 1.0.0 Complete Enterprise Insurance Management Suite. This is not the final release or a release candidate eligible for production. Derived from the supplied Complete-v5 plus NexSure Alpha 13 integrated source.

## Executed increment
- Loss intake for issued policies checks actual native submission status, binding date, proposed coverage dates and rejects future notifications. A date match is not an admission of liability; exclusions, evidence and coverage conditions require review. Draft-policy scenarios remain explicitly unverified.
- Reject duplicate external loss references per policy (trimmed, case-insensitive for ordinary references) and multiple claim records per notification. Parent row locks use the existing SQLAlchemy connection; PostgreSQL concurrency remains untested. One claim per notification is a conservative restriction until multi-claim allocation is designed; use distinct notifications for distinct loss coverage records, not to bypass controls.
- Reject new loss intake against a cancelled policy. Existing policy cancellation remains disabled.
- 60 SQLite regression cases passed in five installation combinations, with added assertions inside existing cases. No framework, ERP or other app changes; no new DocTypes or reports. Collision scan recorded separately. No frontend or npm changes.

## Mandatory open gates
- Policy issuance beyond restricted motor NGN full advance route; actual amendments, renewals, reinstatement and cancellation/refunds.
- Premium invoicing, collection allocation and reconciliation; actual claims admission, reserve movements and cumulative settlements; ERP payments and refunds.
- Reinsurance execution, capacity, bordereaux, recoveries and reconciliation; commission settlements; life assurance execution.
- Complete applicable IFRS 17 PAA/GMM/VFA subsequent measurement, reinsurance held, financial postings, disclosures and actuarial validation.
- Regulatory template validation, operational automation, dedicated visualisation, operational permissions and separation of duties; legacy data migration; broker app and custom metadata collision checks.
- PostgreSQL concurrency and isolation, browser, security, performance, clean install/upgrade, recovery, comprehensive manuals and acceptance.

Do not deploy for live insurance transactions. Existing 0.1.0a13 source safeguards are retained. Test command from integrated root: PYTHONPATH=".:$(printf '%s:' apps/*)" VELORA_CHART=blank pytest -q apps/velora_nexsure/tests
