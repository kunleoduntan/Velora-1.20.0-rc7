# NexSure — Cumulative features document (1.0.0a7)

Development/staging scope, not production-certified.

| Capability | Current scope |
|---|---|
| Central accounting settings | Four mandatory non-bank GL roles for existing routes; two optional settlement bank defaults; explicit bank selection takes precedence |
| Product and underwriting | Configuration, quotation, reviewed release and restricted issuance |
| Premium collection | Native ERP advance receipt, restricted direct motor NGN |
| Renewal | Separately approved and paid consecutive successor |
| Claims | New admission, signed reserve movements, partial/final settlement, cancellation controls |
| Return premium | Pre-inception full refund and restricted direct untaxed mid-term return; shared-account attribution for supported mid-term route; five native print formats; native centre |
| Premium notes | Original commercial debit note and return credit note; approval, numbering, source links, one additional print format, native centre and register; no independent financial postings |
| Commission and VAT | Retained commission and original-tax calculation helpers only; no actual broker/VAT posting |
| Coinsurance/reinsurance | Preparation and estimates; actual settlement pending |
| Life/actuarial/IFRS 17 | Preparation/scenarios; full execution pending |
| Regulatory/solvency | Preparation, not certified statutory returns |
| Readiness | Configuration report, Excel, operational registers; not production qualification |

## Registered metadata inventory

| DocType | Type |
|---|---|
| Actuarial Discount Curve | Parent document |
| Actuarial Discount Point | Child table |
| Annuity Estimate | Parent document |
| Beneficiary Nomination | Parent document |
| Beneficiary Share | Child table |
| Claim Admission | Parent document |
| Claim Assessment | Parent document |
| Claim Disbursement | Parent document |
| Claim Recovery Estimate | Parent document |
| Claim Reserve Movement | Parent document |
| Claim Reserve Proposal | Parent document |
| Claim Settlement Proposal | Parent document |
| Claims Development Cell | Child table |
| Claims Development Estimate | Parent document |
| Class of Business | Parent document |
| Coinsurance Arrangement | Parent document |
| Coinsurance Share | Child table |
| Group Life Estimate | Parent document |
| Group Life Member | Child table |
| IFRS 17 Contract Group | Parent document |
| IFRS 17 Initial Measurement | Parent document |
| IFRS 17 Measurement Cashflow | Child table |
| Insurer Profile | Parent document |
| Insurer Regulatory Return | Parent document |
| Life Benefit Estimate | Parent document |
| Life Premium Estimate | Parent document |
| Life Product Terms | Parent document |
| Loss Claim | Parent document |
| Loss Notification | Parent document |
| Mortality Rate | Child table |
| Mortality Table | Parent document |
| Policy Amendment | Parent document |
| Policy Balance Reconciliation | Parent document |
| Policy Contract | Parent document |
| Policy Coverage | Child table |
| Policy Loan Estimate | Parent document |
| Policy Operational Follow Up | Parent document |
| Policy Premium Refund | Parent document |
| Policy Service Request | Parent document |
| Premium Advance Collection | Parent document |
| Premium Instalment | Child table |
| Premium Note | Parent document |
| Premium Rating Factor | Child table |
| Premium Rating Table | Parent document |
| Premium Schedule | Parent document |
| Product Coverage | Child table |
| Product Version Coverage | Child table |
| Product Version Factor | Child table |
| Quotation Coverage | Child table |
| Quotation Rating Factor | Child table |
| Reinsurance Agreement | Parent document |
| Reinsurance Cession Estimate | Parent document |
| Reinsurance Recovery Estimate | Parent document |
| Reinsurer | Parent document |
| Return Premium | Parent document |
| Solvency Scenario | Parent document |
| Underwriting Accounting Settings | Parent document |
| Underwriting Authority | Parent document |
| Underwriting Case | Parent document |
| Underwriting Commission Estimate | Parent document |
| Underwriting Distribution Partner | Parent document |
| Underwriting Product | Parent document |
| Underwriting Product Version | Parent document |
| Underwriting Quotation | Parent document |
| Underwriting Review | Parent document |
| Underwriting Risk Assessment | Parent document |

## Native reports
- Accounting Mapping Readiness
- Admitted Claim Balance Register
- IFRS 17 Measurement Scenario Summary
- Insurer Regulatory Return Preparation Summary
- Life Estimate Summary
- Loss Notification Summary
- Policy Contract Preparation Summary
- Policy Operational Follow Up Summary
- Policy Reconciliation Review Summary
- Policy Service Summary
- Posted Claim Disbursement Register
- Posted Claim Reserve Movement Register
- Posted Policy Premium Refund Register
- Premium Note Register
- Reinsurance Estimate Summary
- Return Premium Register
- Return Premium Settlement Summary
- Solvency Scenario Summary
- Underwriting Commission Estimate Summary
- Underwriting Distribution Partner Summary
- Underwriting Product Configuration Summary
- Underwriting Quotation Summary

## Native print formats
- Return Premium Calculation Sheet
- Return Premium Cancellation Endorsement
- Return Premium Credit Note
- Return Premium Refund Advice
- Return Premium Accounting Schedule
- Premium Debit / Credit Note (one dynamic template)

## Release boundaries
All existing financial postings use native ERP. No shared code, JavaScript, frontend or npm changes. Alpha 6 flexible bank selection is preserved. Alpha 7 recognises shared advance credits and debits attributable to native premium collections, return premiums and completed pre-inception rescissions. Unattributed or measured balances are blocked; this is not a general-purpose IFRS 17 subledger. The separate pre-inception authorisation controller and shared refund payable account have not been refactored into a universal source-allocation service.

Original debit notes are non-posting commercial charges against an approved unbound direct untaxed motor NGN proposal. Credit notes document an already-posted Return Premium; they do not duplicate its accounting. Additional premium notes, broker/agent note lifecycles, note correction/reissue, actual VAT recovery, coinsurance/reinsurance settlement, full IFRS 17, PostgreSQL and browser qualification remain outstanding. See USER-MANUAL.md and V1-A7-RELEASE.md.
