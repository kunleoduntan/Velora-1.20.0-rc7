# Installing and first set-up

1. Install `carematrix` **and `velora-erp`** (required: it is the only finance engine) into the Velora environment; add both to the site's apps; run migrate.
   `after_install` creates the starting roles, the settings record, and reference data.
2. Open **CareMatrix Settings**.
   * *Roles & Approvals*: confirm which role holds each capability (change freely).
   * *Billing*: set the receivable, deposit/advance, cash and bank accounts, default income account(s), customer group and currency, choosing from your ERP chart of accounts.
   * Choose the **Service Item Group** and **Service Unit** (an ERP Item Group and Unit of Measure): services are billed on ERP service items created there on first use.
   * *Free issues*: choose the **Free Issue Account** (an expense account, for example "Medicines given free"). Medicines, vaccines and supplies given without a sale (charity, staff, samples, programmes, hospital use) leave stock through ONE ERP Stock Entry (Material Issue) that debits this account and credits the inventory account; a single document can override it. The install check shows a warning until it is set.
   * *Donations received*: record them in the ERP as a Stock Entry of type Material Receipt with the donor's account as Source Account (debits inventory, credits that account). CareMatrix keeps no second record.
   * Run `POST /api/carematrix/call/install_check.report` (or `posting_sources.finance_readiness`): every posting source must be ready.
3. Create masters in VeloraERP (Branch, Department, Warehouse, Supplier, Unit of Measure, Item Group, Cost Centre, Customer Group, Inventory Settings accounts), then CareMatrix practitioners, services and price lists.
   For each medicine create an ERP **Inventory Item** (stock item, tracking *Batch*, with its expense/cost-of-sales account) and link it on the **Healthcare Medication**. Receive stock with an ERP Stock Entry or purchase receipt; dispensing then issues from the **Pharmacy Warehouse** chosen once in CareMatrix Settings (a Delivery Note per dispensing; the bill carries the charge but does not issue stock).
4. Health folio protection is applied automatically (row policies by role). Roles mapped to *folio.custodian* see every Normal entry; everyone else sees only patients they are
   treating or hold a current Folio Access grant for; Sensitive entries need a Sensitive grant.
5. Scheduler: the app registers its hourly/daily jobs (appointment release and reminders, overdue invoices, expiry, immunisation reminders, daily admission billing...). The
   Velora worker must be running.

HTTP: `POST /api/carematrix/call/<module>.<function>` and `POST /api/carematrix/doc/<DocType>/<name>/<method>`; public certificate check at the portal action `carematrix-verify`.
