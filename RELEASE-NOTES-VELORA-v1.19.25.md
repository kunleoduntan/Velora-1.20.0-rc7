# Velora 1.19.25 / VeloraERP 2.106.20 — General Source Audit and Accounting Integrity

Baseline: the complete 1.19.24 source ZIP, including ERP 2.106.19. This is a source-audit and corrective release, NOT a full functional completion or production certification. UI source and bundled compiled Desk unchanged. Manufacturing remains outside scope. EnergyOne was not present in the audited source and has not been audited or changed.

## Corrections implemented

1. Posting Integrity Audit now compares the 30 copied posting-line fields (amounts, party, cost centre, dimensions, dates, external and settlement references, tax metadata, asset/item/project and FX role) and nine posting-header fields against the ledger, checks the deterministic ledger entry key, active posting status, both currency balances and all four envelope totals. Historical inconsistent records may be reported; no records are repaired or deleted automatically. This is a structural integrity check, not a proof of correct original business instructions or complete authority checking. It cannot find an entirely absent posting unless another reconciliation identifies it. Account snapshot values are historical, not compared against today's account master.
2. Financial Posting Engine rejects an explicit zero exchange rate; missing rate retains the existing default. The fix is at the central engine, not a claim that every source form handles rate validation identically.
3. Facility Amendment now supports explicitly changing interest to zero via Change Interest Rate. Nonzero historical amendments retain their prior treatment. Native schedule, permission-aware preview and cancellation share the same rate-change semantics. The schedule still uses its existing interest and accrual conventions; this does not revise all historical treasury contracts.
4. Release gate runs Admin, Governance and ProjectOne test suites in separate processes as well as framework and ERP. It retains a machine-readable general source audit. No bypass of existing qualification stages. Added metadata integration tests to confirm ERP owns the canonical accounting DocTypes and incompatible legacy apps cannot override them.
5. New repeatable general_source_audit.py inventories Python, JSON, JS/TS source, metadata and test files; checks Python and JSON syntax and repeated fields and normalizes DocType path names. It lists duplicate names across optional apps. It does not count dynamic registrations or execute every source file.

## General audit scope and evidence

| Area | Observed evidence | Residual assurance work |
|---|---|---|
| Framework permissions, authentication, workflow, row security, release gate | 40 selected tests passed | Full suite, tenant isolation under production configuration, penetration test |
| ERP posting and controls | New three-test audit group and four targeted advanced/treasury regressions passed; active GL/envelope comparison strengthened | Complete source-specific authority matrix, missing-posting coverage, concurrent posting/closing |
| Batch journal, bank, cancellation and amendment | Source retained from preceding release; prior tests documented in included notes | Full batch and bank reconciliation-lock integration regressions |
| Inventory and fixed assets | Metadata and syntax inventory; previous qualified scope retained | Live stock, valuation, asset/subledger and cancellation scenario matrix |
| HR, payroll, tax and treasury | Metadata and syntax inventory; treasury rate regression passed | Payroll officer delegated access, independent statutory obligations and remittances, jurisdiction-specific statutory verification |
| Investments | EIR/report and posting audit regression passed | Actual IFRS 9 EIR posting, transaction costs, impairment/ECL, modification and migration |
| Admin | 11 renewal/approval tests passed | Complete 68-test collected baseline suite |
| Governance | 9 automation/export tests passed | Complete 203-test collected baseline suite |
| ProjectOne | 36 financial control/workflow tests passed | Complete 276-test collected baseline suite |
| Cross-app metadata | 3 compatibility tests passed | Combined live install, migration, cross-app transactions |
| Native React and local calculations | 42 standalone JavaScript scenarios passed | Full TS typecheck, React build, live browser and print tests |
| Reporting | Selected export tests and metadata loading | All-report populated fixture and Excel/PDF verification |
| Deployment | Prerequisite gate actually failed; archive checks and preflight passed | All staging gates, rollback rehearsal, PostgreSQL concurrency |

106 non-overlapping selected Python tests passed in the groups listed above (40 + 3 + 4 + 11 + 9 + 36 + 3). One earlier isolated EIR/audit test overlaps the group of four; not double-counted. An initial compatibility test called the effective metadata getter without an active site; corrected the test to inspect base metadata and reran all 39 ProjectOne/compatibility tests successfully. At baseline 3,160 framework+ERP tests, 68 Admin, 203 Governance, 276 ProjectOne collected successfully; six new tests added. Collection is not execution. The full suite was not executed this turn.

Static audit: 2,211 Python files, 779 JSON files, 346 JS/TS source files (inventory only), 649 file-defined DocTypes including 173 child tables, 93 file-defined reports, 381 Python test files in scanned areas. Zero Python syntax/JSON syntax/duplicate field/name-path findings after normalizing hyphens. 16 duplicate DocType names across alternative applications; registry rejects collisions. This includes Customer, Account, General Journal, Receipt, Payment, Sales/Purchase Invoice, batch processing. Do not co-install velora_accounts or velora_demo with velora_erp. Both legacy alternatives loaded independently; retain existing data, do not auto-uninstall or migrate. ERP + ProjectOne + Admin + Governance + Notify + Search base metadata loaded together (619 DocTypes, 87 metadata-defined reports). ERP and ProjectOne mutually require one another; use the existing grouped installation mechanism. These counts exclude dynamic reports and do not prove runtime installation. ERP release preflight: 436 JSON files, zero errors/warnings. JS scenarios: 27 preview, 9 reliability, 6 child-fetch. Shell syntax validated.

## Completion register — remaining implementation, not declared complete

P0 financial integrity: comprehensive operational-source/control-account authority rules, historical closing readiness and transactional period-lock/concurrency checks; match/adoption ownership integrated with bank reconciliation locks; independent remittance/obligation reconciliation for PAYE, pension, VAT and WHT; complete unapplied cash allocation lifecycle.

P1 advanced finance: effective-interest posting with transaction costs, amortised cost, ECL and modification accounting plus historical migration; unequal-base interbank transfers and bank FX difference accounting; tax-specific VAT/WHT split allocations; delegated finance/payroll access; configurable exception assignment, acknowledgment and escalation. These require populated end-to-end fixtures and accounting policy validation. Do not equate a read-only schedule or liability posting comparison with full standards compliance.

P0 production qualification: current prerequisite run exited 1 because psycopg absent, registry ping failed, disposable QA URL and explicit consent absent, and configured Chromium executable not found. No production React rebuild, full TypeScript check, browser rendering, actual printed PDF verification, dependency vulnerability audit or PostgreSQL concurrency qualification completed. Compiled Desk is retained from the older build. Use 1.19.23 staging instructions, plus expanded gate. Never point destructive QA tests at production or existing company data. Migrate a disposable database and test the new amendment field. Review all financial exceptions rather than automatically adjusting accounting balances.

Run `sh scripts/release_gate.sh` on an appropriately provisioned staging environment. Require successful gate, printed/export artifacts, and successful controlled migration and user acceptance before production deployment. General static audit command: `python scripts/general_source_audit.py`.
