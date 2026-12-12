# Velora rc7 Complete-v5 corrective release — 7 December 2026
NexEstate 0.1.0a7 / VeloraERP 2.106.34 / Framework 1.20.0rc7 (CSS correction; unchanged Python framework version).

## Scope
This is a corrective staging release of the exact recovered Complete-v5 archive. No new modules, database columns, posting engines, industry-app dependencies or npm dependencies. Do not overwrite newer independent installations without reviewing differences. No production-readiness certificate is asserted.

## NexEstate
- Removed VeloraERP from mandatory package dependencies and required_apps. Framework remains mandatory. Optional `erp` extra requires VeloraERP >=2.106.34. The corrected ERP capability marker is independently checked at runtime before estate cash processing. No PMSOne dependency or import.
- Standalone estate operations use existing native controllers; finance functions requiring ERP refuse cleanly when ERP is absent or the external source protection contract is missing. Standalone does not imply an independent financial ledger. Do not uninstall ERP with unresolved financial links or switch accounting mode without backup and reconciliation.

## VeloraERP
- Existing external advance service now rejects applications and refunds if the originating DocType is unavailable, and registers a shared validate hook to reject claims on another installed opted-in application's customer advance via legacy parent receipt fields (`erp_receipt`, `receipt`, or Link to Receipt). The receipt row is locked while checking ownership. Unmarked ordinary ERP advances are unchanged. Existing app-specific receipt, settlement and refund validations still apply. No direct imports of other industry applications, no change to the GL or posting algorithms.
- Versioned ERP capability marker `external_advance_claim_guard = 1` lets NexEstate refuse unsupported ERP builds. The patch covers current parent claim fields, not arbitrary future application custom fields or out-of-band writes; future source-owning applications must opt into the shared source contract. Existing historical claims must be reconciled before migration; the patch does not silently rewrite financial data. Do not uninstall source apps with active linked financial obligations; full uninstall/upgrade qualification is not performed.
- No PMSOne source edits. Existing ERP–ProjectOne mutual dependency is inherited and unchanged; it is outside this correction.

## New button
The shared `frontend/src/styles.css` correction and hash-verified runtime stylesheet overlay are included. `velora/desk/index.html` loads the overlay; the permission checks, JS and dependency lockfiles are unchanged. The original Desk build manifest is retained as historical evidence under release-support, not represented as a fresh verified build. The overlay is a CSS-only hotfix on the exact base assets, not a newly compiled Vite bundle. Official prebuilt installer validation still requires a fresh build. Existing deployments with the exact baseline can use the included hash-checking hotfix script; no npm is required for that operation. For a different base, the script refuses to apply; rebuild or qualify a compatible patch instead. See release-support/desk-hotfix/.

## Verification on disposable SQLite databases
- NexEstate cross-application receipt claim and capability test: 3 passed, 1 skipped (ERP-only case deliberately skipped in standalone mode). A posted estate advance for the same ERP customer was rejected by PMS Guest Deposit through the shared hook. An ordinary hotel advance was accepted, duplicate hotel claim rejected, and ERP balances remained correct.
- Native metadata registration and master/report execution: 10 passed, 30 deselected, across 5 configurations: standalone, PMSOne without ERP, ERP with its inherited ProjectOne prerequisite, ERP + ProjectOne + PMSOne, and all bundled apps. No metadata collisions in these runs.
- Existing PMSOne deposit/refund and cash receipt tests: 2 passed.
- Existing NexEstate deposit application/refund and standalone financial refusal tests: 2 passed, 2 skipped (mode-inapplicable cases).
- Independent native install_app test passed with both ERP and PMSOne not importable: 112 registered NexEstate definitions, operational master record creation, and refusal of ERP financial service. No customer data used.
- NexEstate wheel built; metadata verified mandatory Framework only and optional ERP >=2.106.34. Package versions were bumped after the targeted runtime checks; browser and wheel checks were performed against the final files.
- Fresh Chromium stylesheet fixture: 256 normal/hover contrast checks passed, minimum 4.558:1, including focus and disabled states. Not authenticated end-to-end browser testing.
- 17 completed targeted pytest cases passed in total, 3 mode-specific skips; standalone installation and CSS checks are separate. The full NexEstate suite was interrupted by the execution limit and is not counted. Full ecosystem regression, PostgreSQL/concurrency, full authenticated Desk, formal upgrade/uninstallation and production deployment remain unqualified. psycopg is unavailable in this environment.

## Staging deployment
Back up databases, source and Desk. Review local version and install the corrected ERP before enabling the estate cash services, with its existing declared prerequisites. NexEstate can be installed independently without ERP. Follow the existing Velora CLI / application install and upgrade procedures on a disposable company; do not use pip alone to install company metadata. For the New button on the matching already deployed Desk, use the supplied `apply_desk_hotfix.py --desk /actual/active/desk` dry-run first, then repeat with `--apply`. Hard-refresh the browser. Roll back through the backed-up index as described by the script. Full source and targeted test evidence are included. This release addresses the requested two discrepancies; the wider NexEstate functional and production closure is not certified.
