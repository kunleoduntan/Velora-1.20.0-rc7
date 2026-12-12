# PMSOne for Velora — v1.0.0a14

**Staging only.** See current RELEASE-NOTES.md for exact scope. Open PMS Operations Console → Restaurant POS to prepare a native draft; save before preparation and confirm actual delivery before submission. Food cost view uses the native PMS Restaurant Food Cost Analysis report; missing cost evidence is not zero. No direct accounting or payment handling in POS. Existing current-day restaurant drafts must be resolved before Night Audit. Browser qualification remains outstanding.

## Alpha 14 — Guest recognition and event quotes

Under Commercial and guest intelligence, submit a PMS Loyalty Programme with a property, effective period and increasing visit thresholds. Enrol guests via PMS Loyalty Membership with evidence of opt-in. Run PMS Loyalty Recognition for the property and as-of date to see current active memberships and observed check-in-based tiers. Cancel membership using native permissions to withdraw recognition. Record structured PMS Guest Preference with evidence of consent; withdraw rather than delete. Submit a PMS Event Package with venue, date validity, attendee bounds, fees and inclusions. Select it on Event Booking; the controller computes the net quote and preserves its terms on submission. Review PMS Event Commercial Register and export Excel. Neither recognition nor event quotation posts financial transactions. Read RELEASE-NOTES.md for scope and blockers.

## Alpha 13 — Commercial rates and repeat guests

Create a new Rate Plan with Restricted Corporate Customer set to an active ERP company Customer code. Leave the field blank for ordinary public pricing. Submit a PMS Corporate Rate Agreement for each eligible guest and plan, with contract reference, evidence, inclusive start and exclusive end date, and fixed net nightly rate. Creation and approval use native permissions and any configured workflow; the author requires access to the ERP Customer. Select the restricted plan in Reservation or PMS Stay Extension. The full interval must be covered by exactly one submitted agreement and pass the plan's existing stay restrictions. The controller calculates the amount and stores the agreement reference and nightly price snapshots. No payer authorization or financial posting is created by the rate agreement. Future use can be stopped by deactivating the restricted rate plan; cancellation of an agreement follows native linked-document controls. Do not edit confirmed reservations to change pricing. Use the PMS Repeat Guest History report for a property and date interval; it counts distinct visible reservations with submitted check-ins, not lifetime stays, loyalty balances or bookings without arrivals. Excel export is available.

## Historical Alpha 8 and earlier guidance

# PMSOne for Velora — v1.0.0a8

**Staging only.** See RELEASE-NOTES.md for the current scope and browser blocker.

## Alpha 8 operations console

Open PMSOne > Operations console > PMS Operations Console. Create one record per property as manager, select the property, save and reopen. The installed-app React extension uses native reports and opens native controlled forms. Browser rendering is not qualified; use native reports as fallback. No financial or inventory posting changes.

## Historical Alpha 7 and earlier guidance

# PMSOne for Velora — v1.0.0a7

**Staging only. Beta 1 and production qualification gates remain open.** Complete native application replacement for Alpha 6; framework and ERP are unchanged. Baseline: supplied Velora rc7 audit-fixes archive (internal version 1.20.0rc6). See RELEASE-NOTES.md for current verified features and limitations.

## Alpha 7 — bounded enterprise closure

- Use **PMS Invoice Reissue** after a native ERP cancellation: select property, enter the cancelled invoice name and reason, and submit with both PMS and ERP permissions. The new Sales Invoice is a draft native amendment of the cancelled invoice. It retains the original amount, tax, payer and dates, without copying approval identity, settlement, or posting batch. It must pass normal ERP approval, fiscal period and posting controls. No automatic receipt allocation, refund or price change. If its draft is deleted, use a reviewed native amendment with clean financial and approval fields rather than submitting another permanent reissue request. Native browser Amend prefill is not qualified; use the new document in staging.
- **PMS Guest Folio Settlement**: select property and reservation, run native report, export Excel as permitted. Distinguishes unbilled, draft, reversed, cancelled, restricted, posted and outstanding charge shares. Includes generated operational charges only, not future/unaudited accommodation. Blank financial values are unknown, never zero. Customer advance evidence must be reviewed independently; never subtract it from ERP receivables without a native allocation.
- 63 DocTypes, 55 visible parents, 35 reports; 54 SQLite regression tests passed across three groups. Alpha 6 upgrade and combined schema smoke passed. Staging only.
- Historical instructions below are retained for context. Current RELEASE-NOTES.md supersedes historical limitations only where explicit.

## Alpha 6 increments

- Two-payer base-currency taxable split billing using one effective approved exclusive percentage tax rule, exact two-decimal reconciliation and native ERP posting. No-tax split remains supported.
- Walk-in dine-in orders against existing ERP customers, no fictitious guest reservation. PMS Walk-in Billing generates a draft native Sales Invoice for the submitted order. One uniform reviewed tax treatment per order. Use native ERP Receipt for settlement.
- Cash Receipt Check can reference an actual walk-in order or a reservation and accepts authorized ordinary, corporate and split payer receipts. Still selected, fully allocated same-day single-line base-currency cash receipts only. No automatic variance posting.
- Native Booking Calendar Matrix, Kitchen Preparation Queue, Walk-in Billing Reconciliation and updated daily operational revenue report. Excel export through native report engine. No custom graphical console.
- Offline mapping check: `python -m pmsone.migration_preflight mappings.xlsx`. Sheet `Mappings`; columns in order: `property`, `legacy_doctype`, `legacy_reference`, `target_doctype`, `target_reference`, `source_sha256`, `review_evidence`. All values literal text; max 10,000 rows. No database writes or authentication. Review original sources and target records independently.
- 62 DocTypes, 54 visible parents, 34 reports. 51 regression tests passed on SQLite; Alpha 5 upgrade and combined registry smoke passed.

Remaining critical finance dependencies, POS/visualisation, integration, migration and qualification gates are listed in RELEASE-NOTES.md. The following operational instructions include historical Alpha 1–5 guidance; current release notes supersede older limitations only where stated.

## Install or upgrade (staging)

1. Back up the application and each affected database. Extract the ZIP so `pmsone/pyproject.toml` is accessible to the Velora service account.
2. Install the native app using your workspace and target company. Example (adjust path/company):

```sh
sudo -u velora env VELORA_WORKSPACE=/srv/velora/workspace \
 /srv/velora/venv/bin/velora --company COMP-001 install-app /path/to/extracted/pmsone --no-restart
```

For an existing installed PMSOne instance, use the supported Velora app upgrade procedure for your deployment; install-app behavior on already installed apps and exact production CLI commands have not been exercised here. Upgrade was verified by migrating an actual Alpha 4 SQLite database with Alpha 5 source; its reservation and nightly rate snapshot were retained, and extension and night audit succeeded. Confirm metadata migration, permissions and app hub; restart the normal Velora services. Do not install legacy Frappe PMSOne alongside the native app.

3. Assign PMSOne Manager, PMSOne Front Desk, PMSOne Auditor through native role administration. ERP invoice preparation requires the appropriate ERP roles as well. Do not assume the default roles establish property-specific or field-level restrictions: configure and qualify native row and field policies, segregation of duties and approval workflows before any real deployment. A test without configured approval workflows is not verification of a client's approval rules.

### Critical upgrade caution

Alpha 1 did not preserve the price of each room night. Its existing allocation rows retain a **NULL nightly_rate**. Alpha 2 does not manufacture historic nightly charges from current rates or average reservation totals. Night Audit refuses an occupied legacy room night without a verified snapshot, and rejects unreconciled prior allocated nights. A controlled data review and future migration tool using independently supportable source rates is required before auditing such historical data. New reservations snapshot actual submitted nightly rates. Do not edit historic allocation tables to bypass this control.

## First operational scenario

1. Create Hospitality Property, Room Type, Room, Guest Profile and Rate Plan. Create a property Hotel Business Date before hotel operations; current system date is the upper bound on operational dates. Business date advances exclusively through Night Audit. Alpha 1 front-office staging remains available without a business date, but charge-producing documents require it.
2. Confirm Reservation (multiple assigned rooms supported) and submit Check In. Room availability uses exclusive checkout dates and unique room-night slots; room moves preserve the original nightly price. Mark genuinely unused reservations using PMS No Show (all rooms, no fee; auditable source). With date controls active, early checkout releases unused future allocation, including the checkout date; same-day/day-use checkout is blocked pending separate policy. Operational checkout is not financial settlement.
3. Create PMS Service Rate (food and beverage, laundry, transport, spa or other). Submit PMS Service Order for a completed, room-charged service. For restaurant service create Restaurant Table if dine-in, then Restaurant Order with priced child menu lines. Completed in-house orders generate immutable charges; no restaurant cash/POS or automatic inventory posting is implied. Alpha 3 adds kitchen tickets, versioned recipes and reconciliation to separately posted ERP material issues.
4. Submit Housekeeping Task after cleaning; submit Room Inspection against the most recent same-day completed task. Failure sets room dirty; pass sets inspected. Guest Request queue supports recorded resolution; Event Venue and Event Booking enforce property, capacity and non-overlapping time intervals. Event times are minutes since midnight; no package billing or event orchestration yet.
5. Run Night Audit after resolving all arrivals/no-shows and overdue departures. It generates one operational accommodation charge for each occupied and allocated night using the stored rate, then advances that property's business date atomically. This is operational charge generation, **not automatic GL revenue posting**. Prior unreconciled room-night allocations block closure. Dates currently use server calendar; property timezone, day-use and late-night policy are pending.

## Integrated billing and settlement

The optional VeloraERP adapter activates through its native installed-app external invoice source contract. Standalone mode supports hotel operations and net operational charge reporting; billing request is rejected without ERP installed. No separate financial integration plugin is needed.

- Map Guest Profile to an existing ERP Customer. No customer is auto-created. Use PMS Folio Charge Detail to copy the immutable Charge Reference.
- Create PMS Billing Request for one positive source charge. Choose an active ERP revenue account; specify invoice date equal to charge date and due date. ERP customer and currency are derived; base currency only. Amount and tax are computed, not freely typed. Select either Reviewed No Tax with evidence, or a uniquely effective approved ERP output-tax rule and review evidence. Only tax-exclusive percentage output taxes with two-decimal precision are supported. This is not statutory tax determination; company accounting/tax policy and configured rules must establish treatment.
- Submitting the request creates a genuine draft ERP Sales Invoice in the same transaction, under the operator's ERP permissions. Native ERP validates account types, source data, dates, currency, tax, pricing, approvals and posting. Approval is not hardcoded by PMSOne. Drafts do not post. Separate native ERP submission produces the ledger through its normal engine. Duplicate active invoices, detached source links and mismatched amount, quantity, account or tax are rejected. Sales Invoice must be read with appropriate PMS source permissions. A submitted billing request cannot be cancelled directly; financial/operational compensation and reissue workflow remain unqualified.
- Use ordinary VeloraERP Receipt to allocate payments to submitted invoices. PMS Billing Reconciliation reads the native ERP invoice posted total and recorded settlement/outstanding fields. It is not an independent receivable ledger or bank reconciliation. Missing/hidden invoices, cancelled invoices, inconsistent amounts and unposted drafts need review. Unbilled charges appear in PMS Folio Charge Detail. Alpha 3 adds posted customer-advance evidence, per-receipt cash checks, corporate payer instructions and pre-billing operational reversals. Full cashier sessions, deposit application/refund, foreign currency and multi-folio settlement remain unqualified.

## Navigation and reporting

62 native DocTypes: 54 user-facing parents, six child tables, two hidden internal records. All user-facing parent records are declared in the native application hub. 34 native reports, with standard native Excel export; no CSV code added. Current Room Rack is a table/report, not a drag-and-drop browser UI. PMS Daily Revenue Analysis calculates net accommodation and service charges, charged nights and ADR from visible operational source records; it does not invent historical inventory or RevPAR. Summary reports count source records. Reservation and property visibility uses framework queries; complete custom row/field policy security still needs qualification.

## Test execution

From the supplied Velora source root with this app in `apps/pmsone`:

```sh
PYTHONPATH=apps/pmsone:apps/velora_erp:apps/velora_projectone:. python -m pytest -q apps/pmsone/tests
```

The ERP tests skip if the optional ERP/ProjectOne packages are not available. The recorded run included both, without skips. See `TEST-RESULTS.txt`, `RELEASE-NOTES.md`, test sources and `migration_inventory.json`.

## Alpha 3 operational additions

- Group reservation: choose 2–100 distinct same-property draft reservations. Submission calls each native reservation submit inside one transaction. Any collision or permission/workflow rejection rolls back the complete confirmation. The group document itself is permanent; member cancellation policy and group rebooking/attrition need further qualification.
- Stay extension: select an occupied room and new departure date on the open property business date. New nights receive independently calculated rate snapshots; existing booking is unchanged. Original reservation departure and amount remain original, not the effective extended values. See PMS Stay Extension Register and room allocation reports.
- Charge correction: Manager role default. Full negative compensating operational charge for a positive unbilled restaurant/service charge only. No partial reversals, accommodation adjustments or GL actions. Any billing request or submitted corporate instruction blocks correction. Charge Detail displays reversed and reversal states. A correction date must be the open property date; this is not an ERP credit note.
- Guest deposit: link a single-line posted base-currency Customer Advance receipt for the mapped guest and customer advance account, with independent reservation-specific evidence. Receipt assignment is operator-reviewed, not proof that a shared ERP customer paid for this particular booking. The report shows original deposit evidence and receipt status, never an available liability balance. Deposit allocation/refund is not implemented. The baseline ERP receipt-specific refund routine is restricted to unapplied Customer Receipt receivables, not Customer Advance liability postings.
- Cash receipt check: one fully allocated same-day guest cash receipt settling a submitted PMS invoice, plus physical count evidence. Variance is recorded, never posted. Not a complete cash drawer/session or account reconciliation; corporate cash receipts are outside this check's current scope.
- Corporate billing instruction: documented corporate guarantee for one complete unbilled charge. The submitted instruction must be selected on the native PMS Billing Request. ERP invoice customer, account, price and tax must preserve source. Splitting a single charge across payers is not implemented.
- Kitchen: create a draft Restaurant Order; submit its PMS Kitchen Ticket to record preparation. Changing menu quantities after ticket submission blocks order submission. A ticket is optional for ordinary room-charge orders, mandatory for recipe reconciliation. There is no KDS, printer integration or ticket amendment lifecycle yet.
- Menu recipes: versioned by effective date, with existing ERP stock items and quantities in the ERP stock UOM. Create a unique property-to-warehouse mapping. Reconcile a completed order with a single independently posted same-date native ERP Material Issue through PMS Kitchen Consumption. It compares expected ingredients with actual stock-ledger quantities and verifies posted valuation. No separate stock issue, standard-cost plug, automatic stock posting, zero-cost issue or quantity variance acceptance is implemented. The report is ingredient cost only, not full profitability. If ERP reverses a referenced issue or receipt, evidence reports flag it; manual exception handling is required.
- Room maintenance: creates a native room block atomically. PMS Maintenance Completion releases only remaining blocked nights from the open completion date, preserving prior nights and the maintenance source. It is a room availability function, not ERP fixed-asset work order integration or proof of physical readiness; housekeeping inspection remains a separate process.
- Resource appointments: same-property active spa, transport or other resources and matching service rates; confirmed reservation and non-overlapping time intervals. Appointments schedule resources only, not charge or automatically fulfil services. Cancel outstanding appointments before reservation cancellation/no-show. Completion and checkout integration need further work.
- External channels: property-specific external room and rate code mapping only. No channel connectivity, credentials, signed webhook, OTA synchronization or provider certification.
- Booking forecast: forward-looking date-level committed bookings, indicative sellable capacity, uncommitted rooms, occupancy percentages and known booked rates. Current physical status is assumed for future dates. Missing nightly price snapshots and booked rooms currently unavailable are identified. Not actual occupancy or posted revenue.

## Alpha 4 operational additions

See [OPERATIONS-A4.md](OPERATIONS-A4.md) for selected-receipt cashier reviews, dining reservations, linen custody, appointment fulfilment, feedback, security incidents, booking calendar and migration evidence. See [MIGRATION-REVIEW.md](MIGRATION-REVIEW.md) for the partial field-level migration review. Alpha 4 adds these controlled increments; it does not complete the full original enterprise scope.

## Remaining work and release gates

- Full legacy field mapping and data migration, including historical missing nightly rate evidence.
- Functional completion: category-level inventory/allotments, group cancellation/attrition, multi-room guest controls, day-use, late arrivals/departures, property timezone, billing and refund compensation, customer-advance application, complete cashier sessions, split folios, multicurrency, POS and payment gateways, automated stock-issue source integration, recipe variance/waste, full linen/laundry and ERP stock integration, full appointment lifecycle, asset maintenance, notifications, full security incident lifecycle and channel APIs.
- Native browser room rack/calendar, KDS, departmental dashboards, Visualisation Centre integration, field and row policy security, workflow qualification, performance/load and all-app regression.
- PostgreSQL concurrency, fresh React build, deployment CLI, installation and upgrade/recovery on target infrastructure and client acceptance. SQLite qualification is not production certification. No changes to Velora Framework or ERP have been made.

## Alpha 10 — tender and linen evidence

For a posted same-business-date, single-line, fully allocated base-currency PMS invoice receipt, use PMS Tender Check to record independently confirmed Card, Bank Transfer or Mobile Money settlement evidence. Compare the confirmed amount with the actual ERP receipt; do not use this as bank reconciliation, payment processing, or full cashier-session coverage. Cash continues through PMS Cash Receipt Check.

For consumed or retired linen, map a dedicated ERP warehouse using PMS Property Warehouse with purpose Linen. Post the actual single-item Material Issue in VeloraERP under its configured approvals. Submit PMS Linen Consumption with the matching stock item, stock-UOM quantity, issue and evidence. Reusable linen dispatches and returns remain custody records, not stock expense postings. Reconcile using the two new native Excel-exportable reports.

See RELEASE-NOTES.md for current qualification and remaining blockers.

## Alpha 11 — enterprise revenue assurance
From the PMSOne hub, open Revenue assurance → PMS Revenue Assurance or PMS Receipt Coverage. Select property, from date, and exclusive to date (1–366 days). The first report follows visible reservations and walk-in orders to charge, invoice and current settlement evidence. The second follows visible posted invoice receipts to evidence and (for cash) review/closing links. Use manager/auditor roles with native underlying document and field permissions; ERP receipt coverage additionally requires ERP read permissions. Excel export is available. No report writes financial transactions. Reports are not historical GL balances or comprehensive bank/till reconciliations.

## Alpha 12 — Management intelligence

Use PMSOne → Management intelligence → PMS Property and Room Category Forecast or PMS ERP Cost Centre Performance. Dates are start-inclusive/end-exclusive (maximum 366 days). Select a property for the forecast, or leave it blank for accessible properties in the current company. Current capacity is indicative; historical occupancy is not inferred. Currency values are not consolidated.

The ERP Cost Centre Performance report is company-wide, not scoped to a hotel. It requires native unrestricted ERP financial read access; the PMS role alone is insufficient. It groups actual posted income and expense ledger lines by cost centre and base currency, separates unassigned activity, uses posting-time root classification, and withholds net movement if a side is missing. Configure and review cost centres on native ERP transactions; for Stock Entry use the header cost centre. Do not interpret this as complete hotel or departmental profit. Shared cost allocation, period completeness, property mappings, and cross-company consolidation require further qualification.

The Operations Console adds Room category forecast and Revenue assurance tabs; both call native report APIs. Browser qualification remains outstanding.
