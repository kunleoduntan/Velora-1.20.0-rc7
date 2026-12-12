# Velora 1.20.0rc7 — audit corrections

Version is unchanged (1.20.0rc7). This release applies the findings of a full source audit.

## Product defects fixed
- **energyone** `environmental_measurement_record.py`: undefined name `exceedance` (NameError) — now `self.exceedance`.
- **energyone** `framework_runtime_adapters.py`: undefined status dict in the adapter path.
- **velora_erp** `fixed_asset_cgu_impairment.py`: missing `db_update_child` import (NameError on save).
- **velora_erp** `fixed_asset_depreciation_run.py`: impairment-ceiling branch used undefined calc/category/start_date/start/days/elapsed.
- **velora/api/finance_requests.py**: undefined `ACTIVE` status set; now a frozenset.
- **Desk `ListView`**: shift-click range selection read a ref after a lazy React state updater had mutated it; the anchor is now captured first.
- **velora/integration_engine.py**: webhook delivery honoured proxy environment variables, bypassing SSRF pinning; the opener now disables `ProxyHandler`.
- **Metadata**: `bank_transaction_coding_rule` and `unapplied_settlement` link filters now exclude group accounts (`is_group=0`).
- **Shipped Desk** (`velora/desk`) was stale relative to source; rebuilt, published, and bound by a new `desk-build-manifest.json`.
- **Docs/packaging**: README install path and status line; `pyflakes` added to dev extras.

## Tests
- New: `tests/test_no_undefined_names.py` (repo-wide F821 guard), energyone and ERP audit regression suites, proxy-webhook test in `tests/test_safe_http.py`.
- Fixed: version-format assumptions for `rc` versions, calendar-dependent (December / next-fiscal-year) time-bombs, wheel test polluting the source tree, stale or brittle vitest cases, flaky PublishPanel test.
- Browser qualification: PDF text check falls back to `pdftotext` when pypdf mis-maps Type 3 font glyphs.

## Known / deliberately not changed
- Version not promoted to 1.20.0 (requires pin and doc changes in ~35 files; `1.20.0rc7 < 1.20` under PEP 440).
- Dev-only npm advisories (vite/vitest/esbuild/ws) need major-version bumps; not shipped at runtime.
- Built-in hubs show their centres unconditionally (design observation).

## Follow-up: chart-of-accounts import and SchoolOne v0.9.8 Desk patch
- **Data Import (update / upsert)** now finds an existing record by the DocType's own naming field (`autoname: field:<x>`, e.g. an Account Group's `group_code`) when the file has no ID column and no `match` option, case-insensitively. Previously a file of master data could not update what already existed and every line failed as a duplicate.
- **Insert-mode duplicates** now return a plain-language hint ("choose Create or update"), and the Desk import page shows it with a one-click switch.
- **Account Group**: a heading with no accounts becomes a group automatically when a sub-group is placed under it; one that already holds accounts is never changed and the error says why. This removes the "X is not a group and cannot contain children" cascade (and the "parent is not an existing Account Group" lines that followed it).
- Re-importing the 68 standard IFRS groups into a damaged chart (EQUITY and LIABILITIES not groups, liability sub-groups missing) now completes with 0 failures; Realign repairs the same damage. Regression tests: `apps/velora_erp/tests/test_chart_import_idempotent.py`, two cases in `tests/test_dataimport.py`, one in `DataImport.test.tsx`.
- **SchoolOne v0.9.8 visualisation Desk patch applied** (hash-verified against its manifest). Typecheck, 755 vitest tests, the SchoolOne Node logic suite, production build and a real-Chrome load of `#/visualisation/schoolone` pass. SchoolOne itself needed no source change: `validate-app` clean, CLI install and migrate clean, 45/45 tests.
- Not done here: SchoolOne legacy-upgrade qualification (needs the unpacked 0.9.2 source), PostgreSQL qualification of the new changes.

## GovernmentOne a11 integration, chart alignment, depreciation populate and sidebar selector

- **Migration Package Centre**: one clear choice. *Align* (recommended) adds what is missing and corrects what differs, matching by account code, keeps your extra accounts and works after posting. *Add missing only* never changes existing records. *Overwrite* deletes and reloads the chart (only while nothing is posted; type the company name to confirm). Preview lists exactly what will change; a backup is attached to Finance Settings first. Fixed: comparison showed false differences when document names differed from codes; apply failed with "Parent account group ... does not exist"; imports of Account Groups now match by natural key and promote a parent to a group automatically.
- **Fixed Asset Depreciation Run**: new *Populate assets* button and dialog (choose asset categories, location, cost centre; see how many are due and why others are left out; add to the run, or create draft runs for all matches in batches of 500). Server-side, so thousands of assets never sit in one form; a faulty asset is isolated and reported. New book setting *Run depreciation automatically*: a daily job drafts a run for each completed month (drafts only; you still submit). Routes: `/api/erp/depreciation/eligible`, `/api/erp/depreciation/create-runs`.
- **Sidebar**: hover, keyboard focus and the current page now have distinct selector colours (also in forced-colors mode); the current page is exposed as `aria-current="page"`.
- GovernmentOne 0.1.0a11 source audited (37 tests pass, installs in order ProjectOne, ERP, GovernmentOne); its Administrator and Functional manuals are updated to a11.
- Limits: PostgreSQL qualification and the end-to-end release gate were not rerun for these changes; Desk uses the Outfit font from Google Fonts with a system fallback offline.

## Buttons, automatic import checks, progress, budget currency

- **Buttons**: every action button (`.rbtn`, as in the Migration Package Centre) has one modern style: tinted default, solid primary, red danger, clear disabled and keyboard-focus states, a spinner when busy. The compact list-view ribbon keeps its small flat style. Honours reduced-motion.
- **Imports run in sequence**: choosing a file in Data Import, Data Migration Package or Setup Copy now checks it immediately (nothing is saved). You then press Import / Copy. Bank statement upload already imported and matched in one step.
- **Progress bar** (accessible, indeterminate) shown during checks, imports, chart alignment/overwrite and Setup Copy. Added because these can take long enough that a button label alone looks frozen.
- **Financial Budget currency**: the currency can now be chosen (default: base currency) with an exchange rate to base. Budget control, adjustments and budget-versus-actual convert to base so they compare with the ledger. A rate is required when the currency is not the base.

## NexEstate 0.1.0a6 merged (estate and property management, development alpha)

- `apps/nexestate` (112 native DocType definitions, 39 enabled registers, reports, hub) is bundled. It declares `required_apps = ["velora_erp"]` and depends on `velora_erp`; install order is ProjectOne, ERP, NexEstate. Its tests pass in the merged tree and it installs and validates in a fresh workspace with only ProjectOne and ERP.
- **Independence**: no framework, ERP or other app source references NexEstate, and NexEstate imports no other industry app. ERP posts nothing for NexEstate unless NexEstate is installed. It brings its own fixtures: none are needed (access is System Manager only; accounts and customers are mapped per lease, never hard-coded), so a company without NexEstate sees no change.
- **Estate cash accounting (built in this release; the supplied archives did not contain it)**. Two generic, opt-in ERP services (`finance/external_cash_sources.py`, `finance/external_advance_sources.py`; hooks `erp_receipt_sources`, `erp_payment_sources`, `erp_advance_sources`; contracts `external_cash_source_contract`, `external_advance_source_contract`) let an industry app own the receipts, payments and customer advances it creates. ERP never imports an app; apps that do not opt in (PMSOne, CareMatrix, GovernmentOne, others) behave exactly as before. An opted-in app with no registered validator fails closed.
  - **Landlord Collection** (rent collected for a landlord) creates an ERP Receipt: Dr bank, Cr landlord funds payable, Cr commission income (landlord's Management Fee Percent). **Landlord Settlement** pays only what is held (collections whose receipt is posted, less earlier settlements) and creates an ERP Payment clearing the liability. Duplicate references, over-payment, deductions and mismatched lines are refused; a receipt cannot be cancelled while settlements depend on it.
  - **Security Deposit** is a Customer Advance receipt (liability to the tenant), capped by the lease deposit. It can be applied only to that lease's rent or the property's service-charge invoices and refunded only after the lease ends and never above the unused balance; applied/refunded figures and status are refreshed from ERP. Leases may now carry a deposit amount (rent escalation is still off).
  - **Service Charge Budget / Invoice**: approved annual budget per estate, Equal or Area-based allocation (computed, not typed); each invoice is capped by the property's share, periods cannot overlap, and submitting creates a draft ERP Sales Invoice that ERP validates back against the source. Consumption-based allocation and penalties are refused.
  - Standalone installs (no ERP) still work: these documents refuse with "requires VeloraERP". Enabled DocTypes: 112 total (Landlord Collection added), 36 listed in the hub. Tests: `apps/nexestate/tests/test_cash_closure.py`.
- **Rent escalation**: Rent Escalation Rule (annual or biennial; compounding percentage or fixed addition) on a lease. Rent Invoices must equal the escalated rent for their date (rent due is quoted in the error). Rules used by a submitted lease cannot be changed.
- **Consumption-based service charges**: a budget names a utility type; each property's share is its submitted meter-reading consumption in the budget year over the estate's total. No readings means no allocation.
- **Instalment sales**: Payment Plan type Installment (down payment percent, 1 to 120 instalments, frequency). Submitting the sale creates a fixed, submitted schedule that adds up exactly to the price (last line absorbs rounding). Each line becomes one draft ERP Sales Invoice (`invoice_instalment`), checked back by ERP against the line; Paid / Overdue come from posted invoices. Milestone and balloon plans are still refused.
- **Allocation and handover**: Property Allocation moves the property to Allocated, records the buyer as owner and completes the sale, only when every ERP invoice is posted and settled (or, with no ERP billing, the certificate records the payment evidence). Cancelling reverses it. Upgrade, downgrade and revoke are refused.
- **Automation** (`nexestate.automation.daily`, scheduler `daily`): expires ended leases, refreshes service-charge and instalment status from ERP, and drafts rent invoices (leases with Auto Generate Invoices) and instalment invoices due within 7 days. It only drafts: nothing is submitted, posted or paid; each item is isolated and the job is idempotent.
- **Portals** (read-only; routes via `api_routes_provider`): `nexestate.tenant`, `nexestate.landlord`, `nexestate.buyer` resources through the framework portal. A person sees only records linked to their own party record; staff link a login with `POST /api/nexestate/portal/invite` (System Manager). Roles: NexEstate Tenant / Landlord / Buyer Portal.
- **PostgreSQL**: all NexEstate tests (set `VELORA_TEST_PG_URL`) pass on PostgreSQL 16, including a concurrency test where two simultaneous settlements of the same landlord funds let exactly one succeed; the ERP cash, refund and advance-application tests also pass on PostgreSQL (QA database `velora_qa_*`).
- **Lease Renewal**: confirming a renewal drafts the next term (starting the day after the current end, new rent, same parties and mappings) for review and marks the current lease Renewed; cancelling is refused once the new lease is submitted.
- Still refused or not built: milestone and balloon plans, allocation upgrade/downgrade/revoke, penalties and late fees, the remaining 55 staged operational DocTypes (visitors, gate, facility booking, AI logs and similar), and Desk screens for the portals (API only). Full-suite ERP and core runs on PostgreSQL were not repeated for this change.
- `scripts/nexestate_release_gate.sh` runs the tests and then fails closed, stating what is outstanding. NexEstate is not a v1.0.0 release.
