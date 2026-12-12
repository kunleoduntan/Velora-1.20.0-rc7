# Staging installation

Install the source package in the existing Velora Python environment (`pip install -e .` from the extracted application root). Register `velora_notify` and `carematrix` for a disposable QA company using the native Velora application registration/migration commands. Do not register ERP for standalone validation. Run migration and the application install hook, then configure CareMatrix Settings, currency, pharmacy location and role capabilities. Configure organisational approvals using native Velora workflows, not source-code edits. Test permissions with non-administrator users.

For integrated staging, install and register compatible VeloraERP before any CareMatrix financial/stock transactions. Configure ERP masters and financial accounts and reconcile all source references. Existing standalone event/stock history prevents automatic backend switching. Never remove ERP or migrate historical data without reconciliation, backup and rollback planning. Existing ERP documents and master links require revalidation: optional external Link fields are now Data references, not dynamic native link selectors.

Standalone scope includes patient operational billing/receipts/deposit/refund, batch receipt and quantity tracking, current-date stock transfers and supplier returns, current acquisition-cost valuation and capitation remittance cancellation. Full procurement, patient medicine returns, historical/GL valuation, other HMO and clinical inventory flows are not qualified. Integrated advance allocation intentionally remains pending, with no simulated cash events. Base currencies must agree; FX is not qualified. See the release notes. Do not install into a live hospital database.

Version 2.2.0 registers 15 editable operational workspaces through native application workspace hooks. Existing named workspaces are preserved. The standalone capitation/receipt/remittance scenario is tested; other HMO paths still require qualification.


Version 2.4.0 adds backend-aware inventory navigation and an integrated ERP Inventory and Procurement workspace. Use ERP v2.106.27 for the new Stock Movement Summary and updated ERP report access controls. Existing customised workspaces are not overwritten. Do not use standalone stock reports for ERP inventory. See RELEASE-NOTES-v2.4.0.md for outstanding gates.

## v2.5.0 correction (supersedes older allocation restrictions above)

Use the Velora 1.19.40 framework and, for ERP integration, VeloraERP 2.106.29. The native ERP source validator and Unapplied Settlement now support qualified base-currency patient billing and noncash deposit applications. Configure finance permissions and workflow; allocations may require a finance operator. Existing refund history, unsupported taxes/currencies, or inconsistent historical source references must be reconciled before continuing. No automatic migration of balances is provided.

The integrated source archive includes `apps/carematrix` but does not register the app in every company's database. Once the source is placed in the workspace and the target company is backed up, use `velora --company COMP-001 install-app carematrix` (replace the ID with the intended QA company), with the required notification application available. A standalone QA company must not register VeloraERP. Rebuild the Desk and run the qualification gates before live deployment.
