# Velora 1.19.18 / VeloraERP 2.106.15 — Investment interest and batch controls

Baseline: Velora 1.19.17, ERP 2.106.14. Manufacturing excluded. No React UI redesign or new frontend engine.

## Implemented
- Existing At Maturity, Periodic and Upfront investment terms retained. Added Upfront and Maturity with a configurable gross interest percentage strictly between 0 and 100.
- Expected payment schedule separates the advance and maturity portions, with exact gross, expected WHT and fee totals after rounding. Scheduled Gross Cash at Maturity is principal plus contractual interest due at maturity, not a record of cash received.
- Upfront receipts are limited to their remaining scheduled gross amount. Late receipts settle existing earned-interest receivables first; excess receipts credit deferred income. Accrual releases deferred income only to the extent cash was actually received in advance, otherwise debits accrued income. Fees and WHT on upfront receipts are handled through existing configured accounts. Actual WHT and fees remain transaction-specific; scheduled rounded amounts are estimates.
- Maturity before the contractual date is rejected. Early disposal with unearned advance interest requires controlled settlement first. Discount instruments must not be configured as upfront-interest instruments. Native form actions prepare transaction drafts; no automatic cash receipt or journal is posted.
- Rollovers use actual net maturity cash for capitalization, not historic interest receipts; principal-only rollovers are capped at actual maturity cash. Split terms are carried into the draft.
- New native Batch Posting Monitor reports one selected Journal Entry Voucher, Batch Bank Transaction or Bank Transaction Processor. Original row, original voucher, amendment chain, status, approval, transaction currency, amount, actual active GL debit/credit in base currency, and exceptions. No ledger mutation. Strict read-scope checks, bounded query, native XLSX export, Accounting Documents hub shortcut. Legacy direct batch postings are not included in voucher totals; archived drafts or missing lineage require review. Report totals are active gross GL movements, not net bank cash. 

## Tests
- Investment integration suite: 14 passed before rollover refinement; final focused rollover and upfront maturity subset: 2 passed (included in the 14 distinct scenarios).
- Final canonical batch subset: 3 passed, including Batch Posting Monitor amendment and XLSX export. 17 distinct Python scenarios across those suites. Monitor isolated test also passed.
- Native investment form JavaScript syntax checked with Node.
- JSON parse, changed Python AST parse and both ZIP integrity checks performed at packaging.

## Remaining / migration requirements
- Standard metadata migration required for two new investment fields and report registration. Back up and test upgrade before deployment. Existing submitted investments are not silently recalculated or reposted. Historical upfront cases posted under the earlier accrual logic require ledger reconciliation before further transactions; new logic does not retroactively repair historical entries.
- Accrual retains the existing straight-line contractual-income method; this is not full IFRS 9 effective-interest amortised-cost accounting, especially for advance coupons, discount instruments and transaction costs. Complete EIR modelling, complex discount structures, early termination refunds and automatic fee/WHT reconciliation remain outside this release.
- New batch monitor requires unrestricted register and ledger read access. No automatic matching, multi-offset bank tax allocation, FX gain/loss automation or universal control-account/subledger reconciliation completed here. Full regression, PostgreSQL concurrency, frontend production build and browser UAT not performed. Earlier compiled Desk bundle remains outdated; rebuild using scripts/release_gate.sh with required npm dependencies.
