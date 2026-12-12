# CareMatrix on Velora: review, fixes and test run

Source: `carematrix_patched_6` (Frappe/ERPNext, 326 DocTypes). Result: a native Velora app, 331 DocTypes, standalone with optional VeloraERP integration.

## 1. Findings (what the Frappe code did that could not carry over, or was wrong)
Original defects, present in the Frappe source:
1. Analytics date filters: `to_date` overwrote `from_date` (4 reports/services), so every range collapsed to one end.
2. Contributing-factor category SQL read a column that does not exist (`severity_impact`).
3. Surgery list ordered by a field that does not exist.
4. Fifteen raw `frappe.db.sql` queries tied to MariaDB and to table names; role sets (`["Doctor","Nurse"]`) hard-coded in about 40 places; ToDo inserts and Has Role lookups used for
   notifications; a rate limiter and cache calls that only exist in Frappe.
5. Every Link to an ERPNext DocType (Employee, Department, Warehouse, Supplier, UOM, Branch, Account, Customer, Item...) made the app impossible to run without ERPNext, and the
   billing code wrote Payment Entries / Sales Invoices directly.

Differences between Frappe and Velora found while testing (each one was a silent failure, not an error):
6. `get_all(..., pluck="field")` returned only `name`, so every deposit balance, advance total and similar sum came back as nothing. Fixed in the bridge.
7. Velora returns money as `Decimal`; the Frappe rules do float arithmetic and crashed on first use. Normalised once in the base controller.
8. Velora's delete event is `before_delete`; `on_trash` and `on_update_after_submit` never fire (a signed record cannot be updated). Seven delete guards and the folio delete hook
   would never have run. Renamed in the build; folio delete now has its own handler, because Velora passes hooks only the document, not the event name.
9. `meta.get_label` / `meta.has_field` do not exist (19 error messages would have raised AttributeError instead of showing text).
10. Twelve whitelisted functions had no visible permission check (care plan hold/resume/complete/discontinue, price-list bulk discount, appointment check-in, interim bill,
    refill approve/reject). Now guarded; a test fails if any new one is added without a check.

## 2. Fixes and design
* **Standalone.** Five CareMatrix masters replace the ERP links; ERP-only references (accounts, customer, cost centre, item, stock entry, asset) became plain reference fields.
  `carematrix/ledger.py` is the only door to money: ERP posting when integrated, Care Ledger Entry (immutable, cancel-by-flag) otherwise. Both pass the same billing flow test.
* **Integrated.** Invoices are Sales Invoices with per-line income accounts and tax; deposits are unapplied Customer Receipts; applying a deposit is a refund plus a receipt
  (VeloraERP has no zero-cash receipt), and a Receipt submitted in the ERP updates the Patient Invoice and claim through a document event. Approval-pending documents stay draft
  and billing is notified.
* **Configurable authority.** 23 capabilities mapped to roles in Settings; no hard-coded roles or approvals; sample workflows are not shipped active.
* **Health folio.** Entries carry an access tag; Velora row policies (kept in step with the capability table) limit who can list them; Sensitive needs its own grant.
* **Scheduler.** Hourly/daily jobs registered in `hooks.py`. Velora has no cron syntax: the 5-minute emergency-wait check runs every minute.
* **API.** `/api/carematrix/call/...` and `/api/carematrix/doc/...` expose only functions marked whitelisted; certificate verification is a throttled public portal page.

## 3. Test run (SQLite, `python -m pytest tests -v`)
    tests/test_api.py::test_whitelisted_functions_are_registered ok
    tests/test_api.py::test_every_reachable_function_checks_permission ok
    tests/test_api.py::test_only_the_certificate_check_is_public ok
    tests/test_api.py::test_public_page_is_throttled_and_says_nothing_for_a_wrong_code ok
    tests/test_api.py::test_routes_reach_only_marked_functions ok
    tests/test_folio_security.py::test_folio_is_scoped_by_grant_and_sensitivity ok
    tests/test_folio_security.py::test_custodian_role_comes_from_the_capability_table ok
    tests/test_folio_security.py::test_a_hospital_edited_policy_is_never_overwritten ok
    tests/test_host.py::test_every_doctype_registers ok
    tests/test_host.py::test_settings_and_policy_seeded ok
    tests/test_host.py::test_policy_reads_the_table_not_constants ok
    tests/test_host.py::test_get_value_set_value_and_exists ok
    tests/test_host.py::test_make_autoname_counts_up ok
    tests/test_host.py::test_dates_and_numbers ok
    tests/test_integrated.py::test_flow_posts_to_velora_erp ok
    tests/test_ledger.py::test_customer_is_created_once_with_the_accounts_from_settings ok
    tests/test_ledger.py::test_invoice_payment_deposit_and_refund_move_the_ledger ok
    tests/test_ledger.py::test_vat_is_carried_on_the_invoice_lines ok
    tests/test_standalone.py::test_app_loads_without_velora_erp ok
    tests/test_standalone.py::test_own_ledger_invoice_receipt_deposit_refund ok
    tests/test_standalone.py::test_ledger_entries_cannot_be_deleted ok
    tests/test_standalone.py::test_cancelling_an_invoice_releases_its_receipts ok
    tests/test_standalone.py::test_billing_flow_registration_to_payment_deposit_and_refund ok
    ======================== 23 passed in 61.22s (0:01:01) =========================

## 4. NOT in this delivery (be aware before relying on it)
* **Desk UI.** Done: the CareMatrix Hub (15 sections, 177 shortcuts, `carematrix/hub_config.py` + `docs/hubs.carematrix.ts.txt`, which must be applied to the Velora frontend's `hubs.ts` by hand and was not run through vitest), the Patient Folio page (`GET /api/carematrix/folio/{patient}/page`), the 3 HMO reports and 4 print formats (Imaging Referral Slip, Lab Referral Slip, Medication Order, Patient Record Card; installed on migrate).
  Not ported: the 16 Frappe workspaces (the hub replaces their navigation).
* **Form scripts: deliberately not ported.** The 171 files in the Frappe source are client scripts (`.js`), not DocTypes. They were ported once through a compatibility layer and then discarded:
  that layer imitated Frappe's browser API on top of Velora's form runtime, which would have made CareMatrix forms look and behave differently from every other Velora form. Velora's own form
  style and ERP forms are used as they are. What the scripts did is covered by metadata (fetch-from, defaults, read-only, depends-on) and by server-side rules, which are all present.
  What is lost: Frappe-only conveniences that were browser behaviour (custom buttons that opened dialogs, live recalculation while typing, HTML dashboard panels on forms). The actions behind
  those buttons remain whitelisted API functions; if wanted, they should return as declarative Velora form actions, not as scripts.
* **Test depth.** 68 tests (one sweeps every DocType; twenty-seven exercise clinical flows): metadata loads for all DocTypes, ERP finance end to end (patient → deposit → invoice → payment → cancellation, and cancelling a payment reopens the invoice), the posting-source register and readiness check, ERP stock (FEFO over ERP batches, a signed dispensing and a vaccination issuing one ERP Delivery Note, cancelling returning it, the invoice billed on the medicine's stock item without a second stock issue, and a stock item typed onto a bill refused), hooks resolve,
  the API permission audit, public-page throttle, folio row policies. The ~100 clinical controllers are compiled and imported but mostly NOT exercised by tests; expect more
  Frappe-to-Velora differences like items 6–9 to surface when each module is used. Tested on SQLite only, not PostgreSQL/MariaDB.
* **Integrated mode caveats.** Deposit application is a refund plus a receipt; VAT is carried as one effective rate per invoice line; ERP stock, fixed-asset and payroll links
  (the old `erp_stock_entry`, `erp_asset` fields) are plain reference fields, not integrations. Custodian roles see Sensitive folio entries only through the whitelisted folio API
  after a Sensitive grant, not in raw lists.
* **Frappe patches** (data migrations from older CareMatrix versions) are not carried: this is a fresh install, not an in-place upgrade.
* **Repository.** Push this to its own repo or branch, not over `kunleoduntan/carematrix`, which holds the Frappe code.

## 5. Finance and inventory correction (this release)
* **VeloraERP's finance engine is the only ledger.** The CareMatrix local ledger, standalone accounting mode and the invented masters (Care Ledger Entry, Care Store/UOM/Supplier-style duplicates) are removed. Billing posts only through ERP Sales Invoice, Receipt and Payment (the ERP source-adapter contract); CareMatrix Link fields point at ERP Customer, Account, Cost Centre, Department, Warehouse, Supplier, Unit of Measure, Branch, Employee, Item Group and Inventory Item.
* `carematrix/posting_sources.py` registers the 7 posting events and `finance_readiness()` reports which are ready; `carematrix/install_check.py` gives a PASS/WARN/FAIL report (including stock medications not linked to an ERP item). Money operations refuse clearly until the accounts are set.
* **Billed lines are ERP Inventory Items.** A medicine bills on the stock item linked on its Healthcare Medication; every other charge bills on a service item (an Inventory Item with Is Stock Item off) that `carematrix/catalogue.py` creates once, in the Service Item Group and Service Unit chosen in CareMatrix Settings. Item code, item group and unit on invoice and claim lines are real Links, no longer text.
* **Medicine stock is the ERP's.** Medication Stock and Medication Stock Movement are removed (with their hub shortcuts, scheduler job and the `pharmacy.stock` capability). `carematrix/utils/stock.py` is a thin adapter: it lists dispensable batches from the ERP stock ledger (no expired or disabled batch, nothing from a quarantine warehouse), chooses earliest expiry first, and issues the dispensed quantity as one submitted ERP Delivery Note (to the patient's ERP customer) per dispensing or vaccination; cancelling cancels that Delivery Note. The warehouse comes from the Pharmacy Warehouse in CareMatrix Settings, so nobody types it each time. Receiving, transfers, counts, scrapping, quarantine and reordering are the ERP's own forms and approvals. 
* **One sale, one stock-out, nothing to reconcile.** The Delivery Note is the only document that moves the stock and posts the cost. The Sales Invoice(s) bill the medicine and do NOT issue stock (Update Stock stays off). Why not stock-out on the invoice: a bill is split between the patient and the HMO into two Sales Invoices that each carry the full quantity, so an invoice-issued stock-out would run twice, or never when the HMO pays everything; and an inpatient bill is issued at discharge, days after the medicine left the shelf. The chain is Prescription → Pharmacy Dispensing → Delivery Note (stock and cost) and Patient Invoice line (charge) → Sales Invoice(s) (revenue). A vaccination works the same way. A stock item cannot be typed onto a bill (it must come from a dispensing or vaccination), and a dispensing or vaccination cannot be cancelled while its invoice stands (Velora refuses it), so the sale and the stock reverse together. The ERP's own policies (for example Selling Below Cost) apply to the Delivery Note.
* **A defect found and fixed on the way:** when one dispensed line was split across two batches at signing, the added row had no name or parent and the save failed; rows added while signing are now linked first.
* Hub is 177 shortcuts (the five Care master shortcuts and Care Ledger Entry were dropped; five ERP shortcuts for Delivery Note, Stock Entry, Batch, Inventory Item and Warehouse added). The three stock counters on the Pharmacy section were dropped because they filtered on the removed record; the ERP's own stock reports replace them.
* Not done: controlled-drug witnessing is recorded on the dispensing and in the Delivery Note line description, but there is no separate controlled-drug register (the ERP has none); stock reservations are not used; the ERP's expiry alerts, not a CareMatrix job, mark expiring batches.

## 6. Clinical core review (this release)

A sweep that creates, saves and submits every one of the 318 DocTypes with realistic minimal data (`tests/test_smoke_all_doctypes.py`) plus twenty-three end-to-end clinical tests (`tests/test_clinical_flows.py`) found and fixed:

| # | Finding | Effect before | Fix |
|---|---|---|---|
| 1 | Seven references said `Payment` (the old CareMatrix name); in Velora that is the VeloraERP Payment document | Taking or refunding a deposit, paying an invoice from the API, the deposit totals that gate an admission, and moving an appointment deposit all failed | They now use Patient Payment. The refund's own ERP Payment (`ledger.cancel`) is unchanged and correct |
| 2 | A critical lab value set the row flag to "Critical", which is not one of its choices | A result with a critical value could not be saved | Flag is now Critical High / Critical Low |
| 3 | The release-chain guard on Lab Test Result, Radiology Report and Treatment Protocol read document flags that did not exist | Every second save of these documents failed | Document flags read as unset instead of failing |
| 4 | Healthcare Insurance Company's `check_hospital_terms` sat inside another function after its `return` | Saving any insurer failed | Method is back on the class |
| 5 | Dates set from `nowdate()` / `today()` / `add_days()` are text; the database layer wants dates | About ten DocTypes (adverse events, infection control, medical errors, surveys, mortality reviews ...) failed on save | Date and Datetime fields are converted before each event and after it |
| 6 | `db_set` in `after_insert` moved the stored `modified`, not the copy in memory | A certificate or consent form could not be submitted in the request that created it | The in-memory copy follows |
| 7 | Drug interactions were checked only on ward orders, one way round, against other orders only | An outpatient prescription never warned of an interaction; a pair listed on only one drug was missed | One symmetric check (drugs written together, active ward orders, valid signed prescriptions). A major or contraindicated pair blocks signing unless the prescriber records an override reason and authoriser (the same override as an allergy) |
| 8 | A bed transfer skipped the ward rules | A woman could be moved into a male-only ward; the admission kept the old bed rate | The transfer applies the ward policy and the new bed's rate |
| 9 | Supply Consumption recorded consumables but issued no stock and billed nothing | Stock stayed wrong; patients were never charged for supplies | Signing it now issues ONE ERP document: a Delivery Note plus a charge on the bill (on the item's own ERP stock item) when used on a patient, or a Stock Entry (Material Issue) when the hospital uses it. A non-stock item is refused; cancelling reverses both |
| 10 | "Medical Supply" repeated the ERP Inventory Item (code, name, group, unit); its row table and "Vaccine Batch Detail" (own remaining quantity) were unused | A second item master and a second stock figure to keep right | Removed. Implant Registry points at the ERP Inventory Item; batches are the ERP's. DocTypes 323 to 320 |
| 11 | A medical error of a type outside medication / surgical / diagnostic / fall was classed "Clinical Error", which is not an allowed class | Those reports could not be saved | Each type maps to a valid class |
| 12 | Free medicines, vaccines and supplies (charity, staff, samples, programmes, hospital use) had no proper document | Stock left with no reason and no account | One ERP Stock Entry (Material Issue) per event: Dr the Free Issue Account (CareMatrix Settings, or a per-document override), Cr the inventory account, with the reason and a cross-reference to the dispensing, vaccination or supply record. No bill is raised. Cancelling reverses it |
| 13 | A donation received had no home | Stock came in unrecorded | It is the ERP's own Stock Entry (Material Receipt) with the donor's Source Account: Dr inventory, Cr the donation account. CareMatrix keeps no second record |
| 14 | A medicine with no selling price could be sold | The ERP refused the delivery at signing, late | It is refused at the prescription with a clear message; it can still be given free |
| 15 | No dose limit | An overdose could be signed | Single-dose and daily-dose limits per medication block signing unless the prescriber records an override reason and authoriser |
| 16 | "Supply Request" repeated the ERP Material Request | A second request document to keep right | Removed; the hub points to ERP Material Requests. DocTypes 320 to 318 |
| 17 | Visit cancel failed: list queries ignored `as_list` and `group_by`; the visit's own order rows pointed at the draft orders | A visit with draft orders, and any lab request with sample collections, could not be cancelled; dashboards miscounted | The data layer now honours both; order rows are cleared before draft orders are deleted |
| 18 | A visit and its orders linked to each other | Neither could be cancelled first | Order numbers on the visit's rows are plain text; the order still links to the visit. Cancel the order, then the visit |
| 19 | A dose could be given against a held, cancelled, completed or unverified medication order | A stopped drug could still be given | The nurse is blocked; holding an order also clears its future doses |
| 20 | A lab request could not create its scheduled sample collection (collector and time were mandatory) | Submitting a lab request failed whenever samples were required | They are filled when the sample is drawn; the request now flows sample, result, verify, approve, submit, critical notice |
| 21 | An operation totalled its charges but billed none | Theatre income never reached the bill | Surgeon, anaesthesia, theatre, consumables, each implant, blood and other costs post once to the bill on submit and are removed on cancel |
| 22 | The emergency visit's three charge figures were typed by hand | They could disagree with the bill | Read-only, calculated from the visit's own invoice lines |
| 23 | Documents waiting for people were not gathered anywhere: tasks were pushed from about a dozen places and went stale | Most pending work (orders to verify, results to sign, samples, invoices, claims) never reached anyone | **My Work** (`work_queue.py`): 27 live queue rules plus the person's open inbox tasks, one endpoint, a Hub badge. Each person sees a queue only if they may read the document and either hold its capability (editable table; six new `work.*` capabilities) or are named on it. Rows open their form and vanish when the work is done |

All fixes live in the build pipeline (`clinical_fixes.py`), so a rebuild from the Frappe source reproduces them. Remaining refusals in the sweep are business rules working as intended (consent, signature, licence, closing requirements).

Still open: no renal-dose adjustment; interactions and dose limits rely on the tables kept on each medication; Surgical Instrument Item and surgery implants hold their own counts and are not yet ERP stock; clinical controllers beyond the flows above are covered by the sweep only.
