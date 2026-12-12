# CareMatrix for Velora

Hospital and healthcare management as a native Velora app: patients, encounters, orders, laboratory, radiology, pharmacy and stock, theatre, inpatient care, emergency,
HMO / insurance (authorisations, claims, remittances, capitation), billing, quality and safety, and a protected patient health folio. 323 DocTypes, 22 capabilities. Printable user manual: docs/manual/CareMatrix_User_Manual.html.

## VeloraERP's finance engine is the only ledger
CareMatrix has no ledger of its own. Every money event (patient and insurer invoices, capitation, receipts, deposit refunds, HMO receipts and withholding write-offs) posts
through VeloraERP's source-adapter contract as Sales Invoices, Receipts and Payments, using ERP masters (Customer, Account, Cost Centre, Department, Warehouse, Supplier,
Unit of Measure, Branch, Employee, Item Group, Inventory Item). Billed lines link to ERP Inventory Items (a medicine's stock item, or a service item created once in the ERP). Medicine stock is the ERP's:
one dispensing (or vaccination) issues one ERP Delivery Note, which takes the stock out and posts the cost; the same record adds its charge to the bill, and the Sales Invoice does not issue stock again. Receiving, transfers, counts and reordering are the ERP's own forms. `velora-erp` is a required app. `carematrix/posting_sources.py` lists the posting sources and `finance_readiness()` says which are ready;
`install_check.report` is the first-run checklist. Money operations refuse with a clear message until the accounts are chosen in **CareMatrix Settings › Billing**.

## Rules that are configuration, not code
* Who may do what is the table in Settings › Roles & Approvals (22 capabilities). System Manager is always allowed; an unmapped capability is allowed to nobody else.
* No company field anywhere. No workflow or approval is hard-coded; in integrated mode the ERP's own approval workflow is honoured (a document waiting for approval is left as
  a draft, billing is notified, and `ledger.submit_pending` posts it once approved).
* Excel is the only import/export format: CareMatrix adds none of its own and relies on Velora's data import/export.

## Install
    pip install -e .            # CareMatrix
    pip install -e ".[erp]"     # VeloraERP (required)
Add `carematrix` to the site's apps, migrate, then fill CareMatrix Settings (see docs/INSTALL.md).

## Tests
    python -m pytest tests -q          # 68 tests, SQLite
See docs/REVIEW.md for findings, fixes and the test run, and for what is NOT in this delivery.

## Desk pieces
* **Hub**: `carematrix/hub_config.py` (15 sections, 177 shortcuts) served by `get_hub`; the frontend patch is `docs/hubs.carematrix.ts.txt` (apply to Velora's `frontend/src/hubs.ts`).
* **Folio page**: `GET /api/carematrix/folio/{patient}/page`, escaped, printable, access-logged.
* **Reports**: HMO Authorization Turnaround, Denial Analysis, Receivables Ageing. **Print formats** install on migrate.
