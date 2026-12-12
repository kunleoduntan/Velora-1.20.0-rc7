# Velora 1.20.0rc7 - Enterprise audit and corrections

Built on 1.20.0rc6 (dependency-installer correction source). The framework version is now 1.20.0rc7 (velora/__init__.py) and every app accepts it.

## 1. Visualisation missing from the sidebar after install
Root cause: the installer's Desk build failed silently in the staged layout. `npm run build` type-checked test files that import `conditions_corpus.json`, which the installer does not stage (TS2307). The old Desk stayed in place, and it has no Visualisation entry.
- `frontend/tsconfig.build.json` (new) excludes tests. `npm run build` now runs `typecheck:build` and then `vite build`. The full `typecheck` and `check` scripts are unchanged.
- `deploy/install.sh` and `deploy/repair-desk.sh` install a verified Node 22 LTS (SHA-256 checked) under `$ROOT/tools/node` when the system Node is older than 18, in place of `apt-get install nodejs npm`.
- The Desk is rebuilt and published into `velora/desk`. `scripts/verify_visual_desk.py` passes (39 manifest assets).
- `index.html` and the manifest are served `no-cache`, and `assets/*` are served immutable (`DeskStaticFiles`, tests in `tests/test_desk_cache_headers.py`). A browser can no longer keep a stale shell after an upgrade.

## 2. Dependencies
- New `docx` extra (`python-docx>=1.1`), included in `all` and in `velora.optional.EXTRAS`.
- `velora_governance` declares `required_packages = ["reportlab>=4.0", "python-docx>=1.1"]`, which `install_app` enforces.
- Tests: `tests/test_optional.py` (13), `tests/test_node_bootstrap.py` (6, using stubbed curl and node).

## 3. Integrity of the code that runs
- 14 Admin controllers imported `frappe.model.document.Document`, so those DocTypes failed to load. They now use `from velora import Document`.
- 6 Admin stubs and 19 EnergyOne/Governance stubs had no controller class, so Registry raised MetaError. They now have the class.
- `scripts/audit_wiring.py` (new): 1093 DocTypes with 0 controller failures, 105 hook paths with 0 unresolved, 113 script reports with 0 broken. Run it in CI.
- Removed a stray `apps/velora_erp/__init__.py` (`__version__ = "0.70.0"`). It made the `apps/velora_erp` folder importable as the `velora_erp` package, which shadowed the real one under some pytest layouts.

## 4. Financial engine integration audit
All posting goes through `velora_erp.finance.engine.post_financial_transaction` (idempotent, savepoint-protected). `adapters.post_source_document` is the ERP source-document entry point.

| Integration | Route into the engine | Finding |
|---|---|---|
| CareMatrix billing, receipts, refunds | ERP native documents (Sales Invoice, Payment) via `carematrix/ledger.py` | **Fixed** (below) |
| EnergyOne | outbox of drafts only, through `services/erp_adapter.py` | Correct. It never posts directly. |
| ProjectOne | ERP source documents | OK (276 tests) |
| Governance and Admin | no posting | n/a |

CareMatrix `ledger.py`:
- `_submit` matched the word "approval" in the error text, so Rejected documents and documents with no workflow were silently swallowed. It now re-raises unless the document is genuinely awaiting approval (`_approval_pending`).
- `_erp_receive` and `_erp_refund` now reject negative amounts, deductions without an invoice, receipts with no invoice and no advance, totals <= 0, and refunds <= 0. `require()` now also checks Payment.
- `submit_pending` ran everything in one transaction, so one bad document rolled back the rest. It now uses one transaction per document, logs failures, and sets `manages_transactions = True`.

## 5. CareMatrix hub and front desk
- Hubs are now generated: `scripts/build_hub_definitions.py` writes `hub_definitions.json`, loaded as `app_hubs` in hooks. There are 15 hubs. Front Desk is first and curated, and Admin is last.
- Front Desk groups: Register & Book, Walk-in & Admission, Pay at the Desk, Insurance & Authorisation, Consent & Communication, Clinic Schedules, Desk Reports. It has 11 overview widgets: today's appointments by status, waiting, deposits outstanding, no-shows, emergency arrivals, payments awaiting approval, invoices owed, authorisations pending, and policies unverified.
- The Front Desk workspace shortcut order is Patients, Appointments, Emergency Visits, Admissions, Take Payment, Invoices, Insurance Policies, HMO Authorisations, Referrals, Patient Consent, Patient Communication.
- "Waiting to be seen" duplicated "Checked in" and is replaced by "In consultation".
- `tests/test_hub_definitions.py` (7) checks that the JSON is in sync with the generator, that every DocType is reachable, and that no widget is dropped.

## 6. Test status
| Suite | Result |
|---|---|
| CareMatrix | 88 passed |
| Admin | 69 passed |
| Governance | 202 passed |
| ProjectOne | 276 passed |
| EnergyOne | 53 passed |
| Framework: optional, cache headers, Node bootstrap | 22 passed |
| ERP finance subset | 88 passed, plus 5 corrected (see below) |
| Frontend (vitest) | 718 passed, 14 failing (see below) |

## 7. Known open items - please read
1. **14 frontend unit tests fail. They are test drift, not runtime failures.** Fixed in the shared mock: the Desk now calls `/api/auth/config` before mounting, and doctypes now request a client script. That brought the failures from 51 to 14. The remaining 14 assert an older UI:
   - the sidebar groups are now collapsible accordions, so links in closed groups are not accessible to the tests (App x10);
   - the report hierarchy rows now carry a toggle glyph (ReportView x2);
   - one MetadataHub test expects only extension hubs, but built-in hubs now appear;
   - one ListView selection-count test.
   Rewrite these assertions to expand the groups first. Do this before GA.
2. **ERP finance fixtures are clock-sensitive.** Four tests seed a single financial year and fail when the run date is close to year-end, because schedules roll into the next year. They pass with the clock at mid-year. Seed the following year as well.
3. **Not verified here:** the nodejs.org download path (tested only against stubs), PostgreSQL, a real server install, and a browser check of the rebuilt Desk. Run `scripts/release_gate.sh` and `velora deps` on staging.

## 8. App install from GitHub (added after field report)
Nothing in Velora generates the failing `pip install git+...#subdirectory=apps/ velora_governance` command. A space had been typed after `apps/`, and the pip path had been repeated as an argument. The governance package itself builds correctly (wheel built locally, 515 files). `deploy/install-apps.sh` (new) builds the address safely, rejects spaces and bad names, uses the server's pip, and prints the follow-up `velora install-app` commands. Documented in `docs/install-from-github.md`.
Note: each app pins the framework (`velora>=1.19.27,<=1.20.0rc7`). Raise that upper bound when you release a later framework version.

## 9. Manual
New chapter `docs/server-installation.md`, "Installing Velora on a server: a guided course" (fresh install, upgrade, forced reinstall, rollback, with or without a GitHub token; checks, error explanations, self-test, cheat sheet). It is linked from `docs/README.md`, `install-from-github.md`, `upgrading.md` and `lifecycle.md`. `tests/test_manual_links.py` fails on a broken manual link or a token-shaped string in the chapter.

## 10. Migration Package Centre, shared mail relay, address suggestions, fuller manual
* **Migration Package Centre** (Desk page, `GET /api/migration-centre/catalogue`, `POST /api/migration-centre/package`, `velora migration-package`): one ZIP with an import file per master DocType (headings, Instructions sheet, up to 20 sample lines, default 5), `LOAD-ORDER.csv`, a manifest and START-HERE. Curated samples for 18 ERP masters; every other DocType gets generic, format-only samples and is labelled so. The Chart of Accounts rows are a placeholder until the standard chart is supplied.
* **Shared mail relay**: `velora mail relay-set | relay-show | relay-clear | relay-test`. A company with its own SMTP keeps it; a company with none sends through the platform relay as "Company Name <relay address>" with the company's reply-to. The password is read from an environment variable and never stored.
* **Address suggestions**: `velora domain suggest "Velora Business Solution"` gives erp.velora.com and alternatives (generic words dropped; `--base-domain` adds name.base-domain). API: `GET /api/platform/domain-suggestions`.
* **Manual**: `docs/server-installation.md` now has Parts 11 to 16 (one vs many companies, install/uninstall per company, update vs upgrade vs force, token or no token per action, why `migrate` is not used, the Centre, addresses, mail).
* Tests added: `test_migration_centre.py`, `test_mail_relay_and_domains.py`. Not verified: a real server run of the mail relay against a live SMTP provider; the Desk has not been browser-tested with the new page.

## 11. Standard IFRS chart of accounts
* Built from the customer's 296-account export: every code kept and the 1xxx/2xxx/3xxx/4xxx/5xxx/7xxx/8xxx arrangement kept; 74 accounts added (intangibles, right-of-use assets, investment property, leasehold improvements, share premium and reserves, non-current borrowings, leases and provisions, income tax expense, contract assets and liabilities, loss allowances); 59 account groups, 76 statement rows and 54 group-to-row mappings. Two duplicates (1190, 8045) are disabled, not deleted.
* New account type TAX_EXPENSE (now 38 built-in types). `Account Type` is excluded from the Centre because the types are installed with the app.
* The Centre delivers these four sets whole by default (`standard_sets`, `--no-standard-sets`, Desk checkbox); hook key `full` in `migration_centre`.
* Tests: `apps/velora_erp/tests/test_standard_chart.py` (types, parents, one statement line per account, and the balance sheet balancing on random trial balances). The full chart loads into a fresh ERP company database with no failures (558 rows).
* Not in this build: no report reads Account Statement Mapping yet, and there is no Cash Flow Statement layout.

## 12. Customer account groups merged into the standard chart
* All 53 groups from the customer's Account Group export are in, with their own names as codes (capitals). Five classes were wrong in the export and are corrected: Other Income (Income), Share premium, Revaluation surplus and Non-controlling interests (Equity), Other accrued expenses (Liability, to be confirmed). "Investment In properties" duplicates "Investment property" and is disabled.
* Added around them: structural groups (Assets, Current assets ...), Deferred revenue (non-current), Intercompany receivables, Selling & distribution costs, Depreciation and amortisation, Other gains, Other losses.
* OCI groups had no accounts: accounts 8950 to 8956 and a Statement of Comprehensive Income layout are added, plus account type OCI_ITEM (39 built-in types).
* Now 68 groups, 378 accounts, 88 statement rows, 64 mappings. Group codes are limited to 30 characters; a test enforces it.


## 13. The standard chart on installation, and Compare / Realign / Reset

- `velora_erp.finance.standard_chart`: `seed` (install; empty chart only; `VELORA_CHART=blank` skips it; Ghana accounts are an optional pack), `compare`, `realign` (by account code, never deletes, refuses to change the class of an account with postings) and `reset` (only with no postings, company name typed). Backup attached to Finance Settings first; activity log entry written.
- Administrator only, checked on the server: `GET /api/erp/standard-chart/status|compare`, `POST /api/erp/standard-chart/realign|reset`.
- Migration Package Centre shows the panel to the administrator only (`StandardChartTools.tsx`).
- ERP tests now run with `VELORA_CHART=blank` by default (they create their own accounts).
- Desk: a stray 401 on one request no longer drops a live session to the login page; the app asks the server once first.
- Not built: a command-line version of these tools.
- Desk: one live-event stream per browser (per company), however many tabs are open. Tabs elect a leader with Web Locks and share events over BroadcastChannel; the next tab takes over when the leader closes. Before, each tab held a connection open and, after about six tabs on plain HTTP, a new tab queued on "Restoring session…".
- Desk: the Visualisation page says "Loading…" or "the server did not return the list" (with Try again) instead of "unavailable"; the sign-in check waits up to 45 s; the session-error panel states the reason.
