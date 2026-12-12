# NexSure 1.0.0a8 / VeloraERP 2.106.35 / NexEstate 0.1.0a8: one consistent set (8 December 2026)

Staging only. No new DocTypes, columns, posting rules or npm dependencies.

## What was checked
- NexSure a7, NexEstate a8 and VeloraERP 2.106.34 came in two different bundles (NexSure with ERP 2.106.33 and NexEstate a6; NexEstate with ERP 2.106.34 and no NexSure). This set uses NexSure a7 with NexEstate a8 and the newer ERP.
- Name collisions: NexSure's 88 DocType and report names against 1,664 existing names across all bundled apps: none (`check_names.py`).
- Independence: neither app lists VeloraERP in `required_apps`; both import it only inside functions that need the ledger and refuse cleanly when it is missing. NexSure's receipts (purpose Other Receipt, source Premium Advance Collection) are owned through the cash-source contract, NexEstate's deposits through the advance-source contract, so the two cannot claim each other's receipts.

## What changed
- VeloraERP 2.106.35: the check that stops one app claiming another app's customer advance runs on every save of every document. Its list of receipt fields is now worked out once per DocType and reused (same rules, same errors).
- NexSure 1.0.0a8: the exact framework pin `==1.20.0rc7` is now `>=1.20.0rc7,<1.21` (package and hook), the way the other apps declare it, so the final 1.20.x can be installed without editing the app.
- User manual wording updated to match.

## Not done
- PostgreSQL, authenticated browser, upgrade and uninstall qualification, and the outstanding financial items listed in the NexSure manual, are unchanged and still open.
