# Velora rc7 — Company access and Shortcut Hub polish

**Baseline:** Velora-1.20.0-rc7-PMSOne-a16-Final-Desk-Corrections.zip. This corrective source bundle retains PMSOne Alpha 16, existing ERP corrections and all previously delivered navigation changes. No business features or accounting changes introduced.

## Changes
- Desk sign-in/profile exposes only active company memberships in active tenants with verified nonempty company-local roles. An unavailable role lookup is excluded from the selector; explicit requests fail closed with a generic 503 if the company database is unavailable. Platform administration retains its separate management view. Revoked/unusable default company IDs are not returned to the Desk. Locked domains reject switch/default operations for another company. The picker refreshes access when opened and hides its choices while verification is pending.
- Explicit company-scoped requests query membership and roles for the named company only. This avoids opening all companies' databases on ordinary list, report and document requests. No cross-company permission caching is introduced. Actual latency and PostgreSQL pool impact need VPS measurement.
- Wider responsive active-company button (380px preferred width) with name, company code, group, clear active/default indication and searchable dropdown. Responsive theme-aware styles and a wider sign-in chooser.
- Shortcut Hub: application group cards (12 per page), section headings, register/report/workspace filtering, global search, 18 results per page, collapsible pinned/recent groups. Actual readable register/report catalogues and existing App Hub metadata are reused. New shortcuts preserve the originating company and open a new tab; create actions are limited to creatable types. Pins and recent shortcuts are isolated by user and company; old unscoped pins are not automatically imported because their ownership is unknown. Recent record visits resolve to their visible register, not a raw document identifier.
- Existing list-view New remains current tab; form/child Link + remains new tab with unique return reference.

## Verification
- SQLite: 26 passed, 3 skipped (PostgreSQL-dependent), 22 deselected in selected platform/default-company/selector regression run.
- Seven modified TS/TSX files syntax/transpilation passed; isolated Node assertions for grouping/search, create permissions, scoped storage and company-aware new-tab routing passed. Previous routing/return-reference isolated checks reran successfully. Added React interaction tests, but they have not been executed.
- **Frontend build blocked:** npm offline cache lacks yallist 3.1.1. The archive retains the earlier compiled Desk assets. It must be rebuilt before deployment. No browser rendering, full TypeScript typecheck, PostgreSQL performance benchmark or full integrated regression was completed in this increment. Do not certify production readiness.

## Installation
Back up the current installation and database. Extract this archive and from the source root run `bash scripts/build-desk.sh` on a host with Node.js (22 LTS recommended) and access to npm dependencies. Use the existing deployment procedure to install the rebuilt source and restart Velora. Hard-refresh the browser. No new migration or PMSOne version increment was introduced by these changes. Verify company visibility for a normal user, locked-domain access, shortcut grouping/search, new-tab routing, same-tab list creation, linked-record return, and live responsiveness before sign-off.
