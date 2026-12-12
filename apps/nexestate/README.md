> **Current corrective release:** See ALPHA7-RELEASE-NOTES.md for current installation, dependency, receipt-ownership and qualification status. Historical instructions below may describe earlier releases.

# NexEstate 0.1.0a1 — native Velora staging candidate

This is not the completed estate management super app and must not be deployed for live transactions. It is the first native, runnable master-data alpha, built on the recovered Velora 1.20.0rc7 GovernmentOne alpha11 integrated archive. The original archive and all existing app files are unchanged. This baseline may differ from a later independently modified customer installation.

## Scope
111 migrated native metadata definitions (94 parent and 17 child); 17 parent masters enabled for System Manager only. The other 77 parent controllers fail closed on validate, submit, cancel and delete. Child records are staged; editable child operations are not qualified. Master deletion and estate hierarchy transfers are deliberately blocked. The 17 enabled masters are listed in migration_mapping.json. Property status is constrained to Available; lead conversion and tenant approval/occupancy are blocked. Banking, portal identity, KYC, file attachments, unsupported link semantics and property valuation/ownership entry remain disabled. Legacy dynamic links, file fields, external links and other unsupported field types are documented in migration_mapping.json; these staged representations are not functional equivalents. Eight conflicting legacy names are prefixed NexEstate; no duplicate ERP/other app DocType was introduced. Country, estate manager and holding company references are staged, not live links. Native naming uses existing field naming where valid or alpha series; historical name preservation and migration require a separate validated import. No existing data migrated.

Five native summary reports and a metadata-driven hub use existing Velora reports and Excel export. Reports are counts of master records, not financial statements or live operations. No npm or shared frontend changes. No Frappe dependency in the native package. The migration_reference directory retains earlier pure Python rules, tests and original metadata candidates for migration work; these are not the active native transaction controllers.

## Tests
From the integrated root: `VELORA_CHART=blank PYTHONPATH=".:$(printf '%s:' apps/*)" python -m pytest -q apps/nexestate/tests/test_native.py`
From migration_reference: `NEXESTATE_SOURCE=/path/to/original/nexestate.zip python -m unittest discover -v`
The native suite initializes fresh SQLite databases in standalone and integrated configurations, validates all metadata/controller registration, exercises property hierarchy, landlord and tenant masters, lead controls, report execution/Excel, guest restrictions and rejection of staged parent insertions. It is not full ecosystem regression, PostgreSQL, browser, concurrency, migration or financial qualification.

## Installation (isolated staging only)
Back up the workspace and database first. Confirm the exact rc7 compatibility requirement and preserve all local modifications. Use the framework CLI to install the extracted `apps/nexestate` folder into a disposable company/site. The existing CLI can install an app on every company if no company is selected: do not run it against a live workspace. See `velora install-app --help` for the baseline's options. No Desk build is required by this app's source changes; browser acceptance remains outstanding. Do not replace a newer framework with this recovered archive without reviewing differences.

## Closure ledger
- Batch 46: metadata registration, partial native controller scope and navigation demonstrated; remaining transactional controllers, native JS, permissions and attachment mapping are open.
- Batch 47: no financial posting adapter enabled; ERP co-installation is not accounting integration. Rent, deposits, landlord funds, service charge, utilities, sales and cancellation need verified native transaction flows and reconciliation.
- Batch 48: five native master count reports completed; operational reports, portals, scheduler and actual visualisation browser acceptance open.
- Batch 49: fresh SQLite targeted tests passed; PostgreSQL driver/server, concurrency, security audit, full regression, browser and real data qualification open.
- Batch 50: source and wheel packaging plus staging instructions prepared; clean customer deployment, upgrade, data conversion and recovery not certified.

No further functional expansion. The remaining programme is completion of existing functionality and qualification. No fictitious postings, duplicate ledger or hardcoded approvals are introduced.
