# NexSure 1.0.0a9: roles, starter masters, branded formats, chart pack

* **Roles.** Each hub section has a User and a Manager role, plus a Viewer and an Administrator per hub (34 roles). They carry the matching permissions on every DocType. System Manager has full access to every DocType: read, write, create, export and print, with delete on records that are not submitted, and submit and cancel on those that are (a submitted record is reversed by cancelling, not deleted).
* **Starter masters on install.** Twenty classes of business (motor, fire, marine, aviation, engineering, bonds, liability, professional indemnity, oil and gas, agricultural, workmen's compensation, group and individual life, annuity, health, reinsurance and others) and the default Underwriting Accounting Settings record are added once. Nothing existing is changed, and a class you delete does not come back.
* **Print formats.** Fourteen more formats that use the company's print branding (letterhead, logo, colours): quotation, policy contract, policy amendment, loss notification, claim file, claim assessment, settlement proposal, claim admission, claim payment voucher, premium advance receipt, premium refund advice, reinsurance agreement, premium schedule and regulatory return. The five Return Premium formats and the premium note format are unchanged.
* **Chart of accounts is not part of installation.** Open Migration Centre, Chart packs, preview the NexSure pack (23 accounts under the standard parents; a missing standard parent is rebuilt automatically) and apply it. Then open Underwriting Accounting Settings, tick "Find and Map the Standard Accounts When I Save" and save. The four non-bank accounts are found by name and mapped; the two bank accounts remain your choice.
* **Hub sections.** The policy administration and claims groups are split into named sections.

See V1-A7-RELEASE.md, USER-MANUAL.md and FEATURES.md for the earlier scope. Staging only.

# NexSure 1.0.0a7 — shared advance reconciliation and commercial premium notes

See V1-A7-RELEASE.md, USER-MANUAL.md and FEATURES.md for current scope and evidence. Staging only. Earlier sections are historical.

# NexSure 1.0.0a4 — Return Premium operational development

See `V1-A4-RETURN-PREMIUM-RELEASE.md` for current scope, accounting controls, print formats, actual test evidence, staging instructions and outstanding gates. Previous sections are historical. Not for live operations.

# NexSure 1.0.0a3 — operational closure increment

See `V1-A3-RELEASE.md` for current implementation, evidence, operating instructions and NO-GO gates. All previous sections and release notes are historical.

# NexSure 1.0.0a2 — operational transaction closure
See V1-TRANSACTION-CLOSURE-RELEASE.md and current TEST-RESULTS.txt. Staging only. Earlier sections are historical.

# NexSure 1.0.0a1 — final-scope development candidate
See V1-CLOSURE-STATUS.md. Earlier sections are historical. Not production-ready.

# NexSure 0.1.0a13 — restricted operational policy and financial integration

**Staging only.** See `ALPHA13-RELEASE-NOTES.md` for the current implementation, exact baseline, usage, evidence and mandatory outstanding requirements. Earlier sections below are historical.

# NexSure 0.1.0a3 — insurance foundation and naming correction
Development preview, not a live insurance system. Baseline: Velora-rc7-NexEstate-v0.1.0a6-integrated-source.zip, framework 1.20.0rc7. No changes to shared framework, ERP, or frontend.

Native: Insurance Profile, Insurance Product, Product Coverage, Rating Table, Rating Factor (Alpha 1 names, subsequently renamed in Alpha 3). Product and rating records are inactive configuration only. The profile records licence information but does not verify licensing or enforce product-class eligibility. Currency is a three-character uppercase code, not a validated ISO list. Native series, child tables, System Manager permissions, hub, summary report and Excel output. No insurer or broker financial posting or policy issuance is enabled. No broker business mode. Other insurance records and their original logic remain in the original upload, not in installed runtime. Migration inventory contains 118 legacy definitions with links, company fields and name collisions; 4 converted, 114 pending. No legacy scripts execute. Configuration import, user role design, detailed workflows, ERP integration, transaction migration and UI browser verification remain pending. Do not install into live insurance operations.

Test: from matching Velora source root, place this app under apps/velora_nexsure, then run `PYTHONPATH=".:$(printf '%s:' apps/*)" VELORA_CHART=blank pytest -q apps/velora_nexsure/tests` against isolated SQLite fixtures. 25 passed across standalone, ERP/ProjectOne, NexEstate, ERP/NexEstate, and full supplied ecosystem. Initial ERP fixture missing ProjectOne corrected. No PostgreSQL or browser tests, wheel/install CLI tests or finance tests performed. This is app source, not an integrated installation bundle. No npm changes.

## Alpha 2 — Batches 11–20 (partial operational foundation)
Adds insurance class, immutable product version with effective dates and coverage/rating terms, preliminary immutable quotations, risk assessment, underwriting authority and case. Product versions hold independently entered terms; no automatic migration from the Alpha 1 coverage/rating tables. Explicit version selection; overlapping periods are not prohibited. A quotation uses sum insured × coverage rate, additive selected factor adjustments, rounded to two decimal places; excludes taxes/levies, fixed or time-based tariffs, actuarial pricing, currency-specific precision and external rate verification. No policy binding, product activation, underwriting decision, automated referral routing or financial posting. Authority is a preliminary limit comparison, not user-level approval. No workflow definitions are seeded. Existing framework workflow engine will be used for approval in a subsequent release. System Manager permissions only; operational roles and separation of duties pending. No changes to framework, ERP or npm. SQLite tests: 30 passed, across five configurations. PostgreSQL, browser, complete legacy data migration, installation upgrade and production qualification pending. Baseline: Velora-rc7-NexEstate-v0.1.0a6-integrated-source.zip. Alpha 1 content above is historical.

## Alpha 3 — Naming correction
See NAMING-RELEASE-NOTES.md, DOCTYPE-RENAMES.json and NAME-CHECK-RESULTS.txt. Run `python check_names.py /path/to/extracted/velora` against the current full ecosystem before each release. All 30 tests rerun successfully.

## Alpha 6
See WAVE-41-50.md for current reinsurance scenario scope and restrictions.

## Alpha 7
See WAVE-51-60.md for the current life assurance scenario scope and qualification limits.

## Alpha 8
See WAVE-61-70.md for actuarial and initial measurement scope and limits. Current version 0.1.0a8; 51 native DocTypes, seven reports, 40 SQLite tests passed. Earlier README sections are historical.

Alpha 9: see WAVE-71-80.md for non-posting financial preparation and limitations.

## Alpha 10
See WAVE-81-90.md for the distribution and operational monitoring increment and limitations. Current regression evidence: TEST-RESULTS.txt.

## Alpha 11
See ALPHA11-RELEASE-NOTES.md and ALPHA10-DOCTYPE-REPORT-RENAMES.json for the current naming and review evidence changes. All earlier sections are historical.

## Alpha 12
See ALPHA12-RELEASE-NOTES.md for native product-version release/withdrawal, tests and remaining limitations. Current version 0.1.0a12. Previous sections are historical.

# NexSure 1.0.0a5
See V1-A5-RELEASE.md, USER-MANUAL.md and FEATURES.md for current cumulative instructions.
