"""Generate each app's chart-of-accounts pack (JSON) from the compact spec below. Codes are five digits (class digit + 2-digit pack id + 2-digit
sequence), so they can never collide with the four-digit standard chart. Packs hang under standard parent accounts and standard account groups,
so the standard financial statement mappings pick the new accounts up automatically."""
import json
import sys
from pathlib import Path

CLASS_DIGIT = {"Asset-NC": "1", "Asset": "2", "Equity": "3", "Liability": "4", "Income": "7", "Expense": "8"}
# section: (key, title, class, standard parent code, account group, account type, [children (name, account type optional)])
PACKS = {
 "nexestate": ("11", "NexEstate - Estate and Property Management", "Rent, service-charge, utility, deposit and property-sale accounts for estate managers, landlords' agents and developers.", [
   ("rent", "Rental income", "Income", "7000", "REVENUE", "REVENUE", ["Residential rent", "Commercial rent", "Short-let income", "Late payment fees", "Rent escalation income"]),
   ("svc", "Service charge income", "Income", "7000", "REVENUE", "REVENUE", ["Service charge - security", "Service charge - cleaning", "Service charge - power and generator", "Service charge - water", "Service charge - general", "Utility recharge income"]),
   ("fees", "Agency and management fees", "Income", "7000", "REVENUE", "REVENUE", ["Property management fees", "Letting and agency commission", "Legal and documentation fees", "Sales commission income"]),
   ("sales", "Property sales", "Income", "7000", "REVENUE", "REVENUE", ["Property sales - completed", "Land sales", "Instalment finance income"]),
   ("rec", "Estate receivables", "Asset", "2200", "TRADE & OTHER RECEIVABLES", "RECEIVABLE", ["Tenant rent receivable", "Service charge receivable", "Instalment sales receivable", "Utility bills receivable"]),
   ("cash", "Estate cash and clients' funds", "Asset", "2600", "CASH AND CASH EQUIVALENT", "BANK", ["Service charge collection account", "Landlord collection account", "Security deposit account", "Sinking fund account"]),
   ("liab", "Landlord and deposit liabilities", "Liability", "4020", "OTHER ACCRUED EXPENSES", "PAYABLE", ["Landlord rent payable", "Security deposits held", "Tenant advance rent", "Service charge in advance", "Sinking fund reserve", "Buyer deposits and instalments received", "Commission payable"]),
   ("exp", "Estate operating costs", "Expense", "8000", "ADMINISTRATIVE EXPENSES", "OPERATING_EXPENSE", ["Estate security costs", "Estate cleaning and waste", "Generator fuel and servicing", "Common area electricity", "Water supply costs", "Landscaping", "Lift maintenance", "Repairs to common areas", "Bad debts - rent", "Rent waivers and concessions"]),
   ("cos", "Cost of property sold", "Expense", "7500", "COST OF SALES", "COST_OF_SALES", ["Land and development costs", "Construction cost of units sold"])]),
 "velora_schoolone": ("12", "SchoolOne - Schools and Education", "Fee income, scholarships, boarding, transport and school operating accounts.", [
   ("fee", "School fee income", "Income", "7000", "REVENUE", "REVENUE", ["Tuition fees", "Registration fees", "Boarding fees", "Transport fees", "Meals fees", "Uniform and books sales", "Examination fees", "Extra-curricular fees", "Development levy"]),
   ("ctr", "Fee reductions", "Income", "7000", "REVENUE", "CONTRA_REVENUE", ["Scholarships awarded", "Fee concessions and discounts", "Sibling discounts"]),
   ("rec", "Fees receivable", "Asset", "2200", "TRADE & OTHER RECEIVABLES", "RECEIVABLE", ["Student fees receivable", "Staff advances"]),
   ("liab", "Fees received in advance", "Liability", "4020", "OTHER ACCRUED EXPENSES", "PAYABLE", ["Tuition and fees paid in advance", "Caution and boarding deposits", "PTA funds held", "Examination fees payable"]),
   ("exp", "School operating costs", "Expense", "8000", "ADMINISTRATIVE EXPENSES", "OPERATING_EXPENSE", ["Teaching materials", "Laboratory and library costs", "Sports and activities", "Boarding catering", "School bus fuel and maintenance", "Examination body fees", "Student welfare and clinic", "Bad debts - school fees"])]),
 "velora_governmentone": ("13", "GovernmentOne - Public Sector (IPSAS)", "Treasury, revenue and expenditure accounts aligned to IPSAS-style reporting for MDAs.", [
   ("rev", "Government revenue", "Income", "7000", "REVENUE", "REVENUE", ["Statutory allocation", "Internally generated revenue", "Tax revenue", "Fines, fees and licences", "Grants received", "Donor funding received"]),
   ("cash", "Treasury accounts", "Asset", "2600", "CASH AND CASH EQUIVALENT", "BANK", ["Treasury single account", "Revenue collection account", "Project and donor account", "Imprest account"]),
   ("rec", "Government receivables", "Asset", "2200", "TRADE & OTHER RECEIVABLES", "RECEIVABLE", ["Revenue receivable", "Staff advances and imprest", "Remittances receivable"]),
   ("liab", "Government payables", "Liability", "4020", "OTHER ACCRUED EXPENSES", "PAYABLE", ["Accrued personnel costs", "Contractors payable", "Retention monies", "Deductions at source payable", "Unremitted revenue"]),
   ("eq", "Accumulated funds", "Equity", "3000", "RETAINED EARNINGS", "EQUITY", ["Accumulated surplus or deficit", "Capital fund", "Revaluation reserve - public assets"]),
   ("exp", "Government expenditure", "Expense", "8000", "ADMINISTRATIVE EXPENSES", "OPERATING_EXPENSE", ["Personnel costs", "Overhead costs", "Social benefits", "Grants and subsidies paid", "Capital expenditure transferred"])]),
 "carematrix": ("14", "CareMatrix - Hospitals and Clinics", "Patient revenue by service line, HMO receivables, pharmacy stock and clinical cost accounts.", [
   ("rev", "Patient revenue", "Income", "7000", "REVENUE", "REVENUE", ["Consultation fees", "Inpatient and ward charges", "Laboratory income", "Radiology and imaging income", "Pharmacy sales", "Theatre and procedures", "Maternity services", "Dental services", "Emergency and ambulance", "Other patient services"]),
   ("rec", "Patient receivables", "Asset", "2200", "TRADE & OTHER RECEIVABLES", "RECEIVABLE", ["Self-pay patient receivables", "HMO receivables", "Corporate client receivables", "Insurance claims receivable"]),
   ("inv", "Clinical inventory", "Asset", "2100", "INVENTORIES", "INVENTORY", ["Pharmacy stock", "Medical consumables", "Laboratory reagents", "Medical gases"]),
   ("liab", "Patient and HMO liabilities", "Liability", "4020", "OTHER ACCRUED EXPENSES", "PAYABLE", ["Patient deposits", "HMO capitation received in advance", "Doctors' fees payable", "Referral fees payable"]),
   ("cos", "Cost of services", "Expense", "7500", "COST OF SALES", "COST_OF_SALES", ["Drugs and consumables used", "Laboratory reagents used", "Imaging consumables", "Locum and visiting doctors"]),
   ("exp", "Clinical operating costs", "Expense", "8000", "ADMINISTRATIVE EXPENSES", "OPERATING_EXPENSE", ["Medical equipment maintenance", "Clinical waste disposal", "Patient catering", "Medical indemnity insurance", "Bad debts - patients", "HMO claim rejections"])]),
 "pmsone": ("15", "PMSOne - Hotels and Hospitality", "Rooms, food and beverage, events and spa revenue with guest ledgers and departmental costs.", [
   ("rev", "Hotel revenue", "Income", "7000", "REVENUE", "REVENUE", ["Room revenue", "Food revenue", "Beverage revenue", "Banqueting and events", "Spa and wellness", "Laundry income", "Parking and other services", "Service charge income - hotel"]),
   ("rec", "Guest ledgers", "Asset", "2200", "TRADE & OTHER RECEIVABLES", "RECEIVABLE", ["Guest ledger", "City ledger - corporate accounts", "Travel agent receivable", "Online booking channel receivable"]),
   ("liab", "Guest liabilities", "Liability", "4020", "OTHER ACCRUED EXPENSES", "PAYABLE", ["Guest deposits and advances", "Gift vouchers outstanding", "Loyalty points liability", "Tourism and VAT levies payable"]),
   ("cos", "Departmental costs", "Expense", "7500", "COST OF SALES", "COST_OF_SALES", ["Cost of food sold", "Cost of beverages sold", "Rooms department costs", "Laundry and linen costs", "Guest amenities"]),
   ("exp", "Hotel operating costs", "Expense", "8000", "ADMINISTRATIVE EXPENSES", "OPERATING_EXPENSE", ["Online travel agent commissions", "Card processing charges", "Energy and fuel", "Property maintenance", "Bad debts - city ledger"])]),
 "energyone": ("16", "EnergyOne - Oil, Gas and Energy", "Fuel, gas and terminal revenue, product inventory, regulatory levies and operating accounts.", [
   ("rev", "Energy revenue", "Income", "7000", "REVENUE", "REVENUE", ["Petrol (PMS) sales", "Diesel (AGO) sales", "Kerosene (DPK) sales", "LPG sales", "Lubricants sales", "Terminal throughput fees", "Haulage and logistics income"]),
   ("inv", "Product inventory", "Asset", "2100", "INVENTORIES", "INVENTORY", ["Petrol stock", "Diesel stock", "Kerosene stock", "LPG stock", "Lubricants stock", "Stock in transit"]),
   ("liab", "Energy liabilities", "Liability", "4020", "OTHER ACCRUED EXPENSES", "PAYABLE", ["Product suppliers payable", "Customer deposits - bulk", "Regulatory levies payable", "Dealers and marketers payable"]),
   ("cos", "Cost of products", "Expense", "7500", "COST OF SALES", "COST_OF_SALES", ["Cost of petrol sold", "Cost of diesel sold", "Cost of kerosene sold", "Cost of LPG sold", "Cost of lubricants sold", "Stock losses and evaporation"]),
   ("exp", "Operating costs", "Expense", "8000", "ADMINISTRATIVE EXPENSES", "OPERATING_EXPENSE", ["Pump and equipment maintenance", "Regulatory fees and permits", "HSE and safety costs", "Fleet fuel and maintenance", "Pipeline and terminal costs"])]),
 "velora_projectone": ("17", "ProjectOne - Projects and Contracts", "Contract revenue, work in progress, retention and project cost accounts.", [
   ("rev", "Project revenue", "Income", "7000", "REVENUE", "REVENUE", ["Contract revenue", "Variation order revenue", "Consulting and professional fees", "Milestone billing"]),
   ("asset", "Contract assets and retention", "Asset", "2200", "TRADE & OTHER RECEIVABLES", "RECEIVABLE", ["Work in progress - contracts", "Retention receivable", "Unbilled revenue", "Advance payments to subcontractors"]),
   ("liab", "Contract liabilities", "Liability", "4020", "OTHER ACCRUED EXPENSES", "PAYABLE", ["Billings in excess of work done", "Client advance payments", "Retention payable", "Subcontractors payable"]),
   ("cos", "Project costs", "Expense", "7500", "COST OF SALES", "COST_OF_SALES", ["Project labour", "Project materials", "Project equipment hire", "Subcontractor costs", "Project travel", "Project overheads absorbed"])]),
 "velora_fxone": ("18", "FXOne - Bureau de Change", "Foreign-exchange dealing, currency stock, spreads and compliance accounts for a bureau de change.", [
   ("inc", "FX trading income", "Income", "7000", "REVENUE", "REVENUE", ["Spread and margin income", "Transfer and remittance fees", "Commission income", "FX revaluation gain"]),
   ("stk", "Currency stock and cash", "Asset", "2600", "CASH AND CASH EQUIVALENT", "BANK", ["Naira till cash", "Foreign currency vault cash", "Cash in transit", "Nostro and correspondent balances"]),
   ("rec", "Settlement balances", "Asset", "2200", "TRADE & OTHER RECEIVABLES", "RECEIVABLE", ["Corporate customer settlements receivable", "Interbank settlements receivable"]),
   ("liab", "Customer and regulatory liabilities", "Liability", "4020", "OTHER ACCRUED EXPENSES", "PAYABLE", ["Customer funds awaiting settlement", "Regulatory levies payable", "Franchise and agent payables"]),
   ("exp", "Bureau operating costs", "Expense", "8000", "ADMINISTRATIVE EXPENSES", "OPERATING_EXPENSE", ["Cash-in-transit and security costs", "Counterfeit and cash shortage losses", "FX revaluation loss", "Compliance and licensing fees"])]),
 "velora_auditone": ("19", "AuditOne - Audit and Assurance Practice", "Fee income, work in progress and practice costs for an audit firm.", [
   ("inc", "Professional fee income", "Income", "7000", "REVENUE", "REVENUE", ["Statutory audit fees", "Internal audit fees", "Tax and advisory fees", "Special assignment fees"]),
   ("rec", "Fees receivable", "Asset", "2200", "TRADE & OTHER RECEIVABLES", "RECEIVABLE", ["Audit fees receivable", "Unbilled work in progress", "Disbursements recoverable"]),
   ("liab", "Client and practice liabilities", "Liability", "4020", "OTHER ACCRUED EXPENSES", "PAYABLE", ["Fees billed in advance", "Client monies held", "Professional indemnity premium payable"]),
   ("exp", "Practice costs", "Expense", "8000", "ADMINISTRATIVE EXPENSES", "OPERATING_EXPENSE", ["Audit staff costs", "Professional body subscriptions and CPD", "Audit software and tools", "Subcontracted audit work", "Professional indemnity insurance"])]),
 "finova": ("20", "Finova - Microfinance and Digital Banking", "Deposits, loans, agent banking and payments accounts for a microfinance or digital bank.", [
   ("inc", "Banking income", "Income", "7000", "REVENUE", "REVENUE", ["Loan interest income", "Loan fees and charges", "Account maintenance fees", "Transfer and payment fees", "Agent banking commission income", "Penalty interest"]),
   ("rec", "Loans and receivables", "Asset", "2200", "TRADE & OTHER RECEIVABLES", "RECEIVABLE", ["Loans to customers", "Interest receivable on loans", "Merchant settlement receivable", "Agent float receivable"]),
   ("cash", "Cash, vaults and settlement", "Asset", "2600", "CASH AND CASH EQUIVALENT", "BANK", ["Teller cash", "Vault cash", "Settlement account with partner bank", "Wallet pool account"]),
   ("liab", "Customer deposits and payables", "Liability", "4020", "OTHER ACCRUED EXPENSES", "PAYABLE", ["Customer savings deposits", "Customer fixed deposits", "Wallet balances", "Agent commissions payable", "Interest payable on deposits"]),
   ("exp", "Banking operating costs", "Expense", "8000", "ADMINISTRATIVE EXPENSES", "OPERATING_EXPENSE", ["Interest expense on deposits", "Loan impairment charge", "Payment processing costs", "Agent commission expense", "Card and channel costs"])]),
 "velora_logistics": ("21", "LogistiERP - Transport and Logistics", "Freight, fleet, fuel and driver accounts for a transport and logistics operator.", [
   ("inc", "Logistics income", "Income", "7000", "REVENUE", "REVENUE", ["Freight and haulage income", "Warehousing income", "Demurrage and detention income", "Customs clearing income", "Courier and parcel income"]),
   ("rec", "Logistics receivables", "Asset", "2200", "TRADE & OTHER RECEIVABLES", "RECEIVABLE", ["Customer freight receivable", "Cash-on-delivery in transit", "Driver advances"]),
   ("liab", "Logistics payables", "Liability", "4020", "OTHER ACCRUED EXPENSES", "PAYABLE", ["Subcontractor and carrier payable", "Customer advances", "Fuel suppliers payable"]),
   ("cos", "Direct trip costs", "Expense", "7500", "COST OF SALES", "COST_OF_SALES", ["Fuel and lubricants", "Driver trip allowances", "Tolls and road levies", "Subcontracted haulage", "Tyres"]),
   ("exp", "Fleet operating costs", "Expense", "8000", "ADMINISTRATIVE EXPENSES", "OPERATING_EXPENSE", ["Vehicle maintenance and repairs", "Vehicle insurance and licences", "Vehicle tracking costs", "Accident and cargo claims"])]),
 "velora_haulage": ("22", "Haulage - Fleet Haulage Operators", "Haulage revenue, fleet financing, driver advances and fleet running costs.", [
   ("inc", "Haulage income", "Income", "7000", "REVENUE", "REVENUE", ["Haulage service income", "Fleet service agreement income", "Standby and waiting-time income", "Fuel surcharge income"]),
   ("rec", "Haulage receivables", "Asset", "2200", "TRADE & OTHER RECEIVABLES", "RECEIVABLE", ["Client haulage receivable", "Personnel advances", "Unbilled trips"]),
   ("liab", "Fleet financing and payables", "Liability", "4020", "OTHER ACCRUED EXPENSES", "PAYABLE", ["Fleet financing facility payable", "Driver and personnel payables", "Client payment advances received"]),
   ("cos", "Direct haulage costs", "Expense", "7500", "COST OF SALES", "COST_OF_SALES", ["Fuel", "Driver salaries and allowances", "Tolls and levies", "Maintenance and tyres"]),
   ("exp", "Fleet overheads", "Expense", "8000", "ADMINISTRATIVE EXPENSES", "OPERATING_EXPENSE", ["Fleet insurance", "Vehicle licences and permits", "Telematics and tracking", "Fleet finance charges"])]),
 "healthsure": ("23", "HealthSure - Health Insurance (HMO)", "Premium income, claims, provider settlements and reserves for an HMO.", [
   ("inc", "Premium and capitation income", "Income", "7000", "REVENUE", "REVENUE", ["Individual premium income", "Corporate premium income", "Retail plan premium income", "Co-payment income"]),
   ("rec", "Premiums receivable", "Asset", "2200", "TRADE & OTHER RECEIVABLES", "RECEIVABLE", ["Corporate premiums receivable", "Retail premiums receivable", "Provider recoveries receivable"]),
   ("liab", "Claims and provider payables", "Liability", "4020", "OTHER ACCRUED EXPENSES", "PAYABLE", ["Claims payable to providers", "Incurred but not reported claims", "Unearned premium", "Capitation payable"]),
   ("cos", "Medical claims costs", "Expense", "7500", "COST OF SALES", "COST_OF_SALES", ["Inpatient claims expense", "Outpatient claims expense", "Pharmacy claims expense", "Capitation expense", "Reinsurance premium"]),
   ("exp", "HMO operating costs", "Expense", "8000", "ADMINISTRATIVE EXPENSES", "OPERATING_EXPENSE", ["Provider network management costs", "Regulatory levies and fees", "Marketing and agent commissions", "Utilisation review costs"])]),
}


def main():
    only = set(sys.argv[1:])
    for pkg, (pid, title, desc, sections) in PACKS.items():
        if only and pkg not in only:
            continue
        base = next(Path("apps").glob(f"*/{pkg}"))
        counters, accounts = {}, []

        def code(cls):
            d = CLASS_DIGIT[cls]; counters[cls] = counters.get(cls, 0) + 1
            return f"{d}{pid}{counters[cls]:02d}"
        for key, st, cls, parent, group, atype, kids in sections:
            head = code(cls)
            accounts.append({"code": head, "name": st, "parent": parent, "group": group, "type": atype, "is_group": 1})
            for k in kids:
                accounts.append({"code": code(cls), "name": k, "parent": head, "group": group, "type": atype, "is_group": 0})
        pack = {"id": pkg, "title": title, "description": desc, "accounts": accounts}
        (base / "chart_packs").mkdir(exist_ok=True)
        (base / "chart_packs" / "chart_pack.json").write_text(json.dumps(pack, indent=1, ensure_ascii=False) + "\n")
        h = base / "hooks.py"; s = h.read_text()
        if "erp_chart_packs" not in s:
            h.write_text(s.rstrip("\n") + "\nerp_chart_packs = ['chart_packs/chart_pack.json']\n")
        print(pkg, len(accounts), "accounts")


main()
