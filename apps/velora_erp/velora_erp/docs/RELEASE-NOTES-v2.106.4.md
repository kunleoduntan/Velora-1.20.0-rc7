# VeloraERP 2.106.4 — Reusable report filters and native draft calculation previews

Requires Velora Framework 1.19.7 or later. Preserves the compact native grouped App Hub, favourites, theme colours, access controls and new-browser-tab shortcut behaviour. No separate navigation or report engine is introduced. EnergyOne 0.88.7 is unchanged.

## Reports
78 report definitions inventoried; 43 contain 83 multi-selection controls, including existing controls. Native `Link` with `multiple: true` and `MultiLink` use searchable chips. Selected values are OR within a field and independent filters intersect (AND). Existing scalar callers remain compatible on opt-in Link fields; empty selection is omitted. No global conversion of single source document filters or range endpoints. Excel remains native XLSX. See audit JSON for all actual fields. The remaining 35 definitions contain no eligible multi-select controls; single-party ledger selectors remain single to preserve statement identity. Do not infer that all possible report combinations have been integration-tested.

## JavaScript architecture
337 DocType metadata definitions (103 child tables) inventoried; 56 have local JS; 37 scripts have new/revised calculation handlers in this release. This is not completion of formula-level coverage for all ERP DocTypes. Use local scripts for deterministic previews and shared `velora.calc` functions; native metadata for relationships; authoritative server validation and posting for financial, tax, valuation, payroll and compliance decisions. Submitted or cancelled records are not recalculated by the new previews. Parent totals refresh after table changes, row removal and bulk changes; parent scripts can request child `preview` on header dependencies. Missing/incomplete invoice inputs clear stale totals instead of reporting invented amounts.

| Area | Preview rule | Authoritative control |
|---|---|---|
| Sales/purchase order and quotation | Quantity × (rate less percentage and per-unit discount); exchange-rate conversion where fields exist | Server pricing, cost floor, tax and approval |
| Invoice | Quantity × net unit rate; tax and header totals; base currency conversion | Server tax and accounting |
| Journal/financial voucher/opening balance | Debit, credit and applicable difference | Posting balance and authorization |
| Payment and receipt | Cash net of offsetting lines; primary accounting total | Allocation, WHT and settlement validation |
| Expense batch | Gross minus line withholding | Valid tax rules and posting |
| Batch bank transaction | Receipts less payments | Server bank ledger |
| Opening stock | Quantity × valuation rate | Stock ledger |
| Cycle count | Counted minus known system quantity | Stock ledger |
| Stock revaluation | Known current quantity × proposed rate, less known current value | Actual costing layers and permissions |
| Fixed asset purchase | Quantity × unit cost | Asset creation and posting |
| Financial budget | Monthly amounts summed | Budget validation |
| Department staff budget | Headcount × monthly cost × inclusive months | Approved staffing policy |
| Financing repayment | Principal + interest + fees; net only if WHT exempt | Accrual clearance and withholding rules |
| Expected credit loss | Known exposure × loss rate; difference from known allowance | Exposure and impairment engine |
| Material request | Quantity and estimated cost totals | Fulfilment and procurement |
| Accrual, payroll payment, advance settlement | Sum entered line amounts | Server approval, outstanding balance and source validation |
| Overtime request | Difference between valid start/end times | Date, overlap and payroll review controls |

Audit inventory identifies remaining numerical read-only field candidates. The presence of a local JS file does not guarantee every field has a preview. Remaining payroll formulas, schedule-based financing, tax rules, FIFO, stock availability, asset schedules, derived balances and posting values require their own server-linked design/verification rather than blind JavaScript duplication. No generated empty scripts were added to non-computational DocTypes.

## Validation and deployment
- Framework focused reports, workspaces and prior corrective regressions: 78 passed, 1 skipped.
- Eight selected existing ERP report tests passed; two additional populated multi-selection integration tests passed (SQLite). Account Ledger and Trial Balance exported valid XLSX in populated test; HR multi-branch/employee intersection checked.
- 10 Node calculation scenarios use actual local scripts with a simulated FormApi. These are not browser integration tests.
- The production React bundle was not rebuilt: npm ci --offline failed because yallist@3.1.1 was absent from the cache. The compiled Desk assets retained in this source archive are not the new UI. Build the Desk using scripts/build-desk.sh in a dependency-enabled environment, then build the wheel. Full frontend typecheck, browser UAT, full regression suite and production database qualification remain outstanding.
