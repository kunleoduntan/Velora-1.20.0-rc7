"""Add business-insight summary reports to each app (declarative: grouping + measures over a DocType, with date filters) and list them in the app's hub.
Every field named in a spec is checked against the DocType; a report naming a field that does not exist is skipped and printed."""
import json, re
from pathlib import Path

S = lambda f, label: {"fn": "sum", "field": f, "label": label}
C = {"fn": "count", "label": "Records"}
R = {  # pkg -> [(report name, DocType, group_by, measures, date_field or None, bucket, description)]
 "nexestate": [("NexEstate Rent Billed by Month", "Rent Invoice", ["invoice_date"], [S("total_amount", "Billed"), S("outstanding_amount", "Outstanding"), C], "invoice_date", "month", "Rent billed and still outstanding, month by month."),
   ("NexEstate Rent Arrears by Tenant", "Rent Invoice", ["tenant"], [S("outstanding_amount", "Outstanding"), S("total_amount", "Billed"), C], None, None, "Which tenants owe rent, largest balances first."),
   ("NexEstate Rent Status Summary", "Rent Invoice", ["status"], [S("total_amount", "Amount"), C], None, None, "Rent invoices by status."),
   ("NexEstate Leases by Status", "Lease Agreement", ["status"], [S("rent_amount", "Annual rent"), S("total_collected", "Collected"), C], None, None, "Lease portfolio by status with rent and collections."),
   ("NexEstate Lease Expiry Calendar", "Lease Agreement", ["lease_end_date"], [S("rent_amount", "Rent at risk"), C], "lease_end_date", "month", "Leases ending each month: plan renewals early."),
   ("NexEstate Deposits Held by Status", "Security Deposit", ["status"], [S("deposit_amount", "Deposits"), S("refunded_amount", "Refunded"), C], None, None, "Security deposits held, applied and refunded."),
   ("NexEstate Service Charge Outstanding by Estate", "Service Charge Invoice", ["estate"], [S("total_amount", "Billed"), S("outstanding_amount", "Outstanding"), C], None, None, "Service charge billed and unpaid per estate."),
   ("NexEstate Landlord Settlements by Landlord", "Landlord Settlement", ["landlord"], [S("rent_received", "Rent received"), S("management_fee", "Management fee"), S("net_payable", "Net payable"), C], None, None, "What each landlord has earned and been paid."),
   ("NexEstate Sales by Status", "Sales Agreement", ["status"], [S("sale_price", "Value"), S("total_collected", "Collected"), C], None, None, "Property sales pipeline and collections."),
   ("NexEstate Properties by Type and Status", "Property", ["property_type", "status"], [S("current_valuation", "Valuation"), C], None, None, "Inventory by type and availability.")],
 "velora_schoolone": [("School Fees Billed by Term", "School Fee Bill", ["academic_term"], [S("net_amount", "Net billed"), S("concession_amount", "Concessions"), C], None, None, "Fees billed per term."),
   ("School Fees by Status", "School Fee Bill", ["status"], [S("net_amount", "Amount"), C], None, None, "Fee bills by status."),
   ("School Students by Class", "Student", ["current_class", "gender"], [C], None, None, "Head-count by class and gender."),
   ("School Admissions by Source", "Admission Application", ["source_channel", "status"], [C], None, None, "Where applicants come from and how they progress."),
   ("School Attendance by Class", "Student Attendance", ["class", "status"], [C], "attendance_date", None, "Attendance by class and status.")],
 "velora_governmentone": [("Government Revenue by MDA", "Revenue Receipt", ["mda"], [S("gross_amount", "Gross"), S("deductions_total", "Deductions"), S("net_amount", "Net"), C], "posting_date", None, "Revenue collected per MDA."),
   ("Government Revenue by Month", "Revenue Receipt", ["posting_date"], [S("net_amount", "Net revenue"), C], "posting_date", "month", "Monthly revenue trend."),
   ("Government Commitments by MDA", "Commitment", ["mda"], [S("amount", "Committed"), C], "commitment_date", None, "Commitments entered per MDA."),
   ("Government Commitments by Funding Source", "Commitment", ["funding_source"], [S("amount", "Committed"), C], "commitment_date", None, "How commitments are funded."),
   ("Government Releases by Type", "Budget Release", ["release_type"], [S("total_amount", "Released"), C], "release_date", None, "Budget releases by type."),
   ("Government Budgets by MDA", "MDA Budget", ["mda"], [S("total_amount", "Budget"), C], None, None, "Budget proposals per MDA.")],
 "carematrix": [("CareMatrix Revenue by Month", "Patient Invoice", ["invoice_date"], [S("total_amount", "Billed"), S("paid_amount", "Paid"), S("outstanding_amount", "Outstanding"), C], "invoice_date", "month", "Billing, collections and balances by month."),
   ("CareMatrix Outstanding by Insurer", "Patient Invoice", ["insurance_company"], [S("insurance_coverage", "Insurer share"), S("outstanding_amount", "Outstanding"), C], "invoice_date", None, "What each HMO or insurer owes."),
   ("CareMatrix Invoices by Payment Status", "Patient Invoice", ["payment_status"], [S("total_amount", "Amount"), C], "invoice_date", None, "Invoices by payment status."),
   ("CareMatrix Admissions by Ward", "Patient Admission", ["ward", "admission_status"], [C], "admission_date", None, "Bed use by ward."),
   ("CareMatrix Appointments by Practitioner", "Patient Appointment", ["practitioner_name", "status"], [S("appointment_fee", "Fees"), C], "appointment_date", None, "Clinic load per practitioner."),
   ("CareMatrix Lab Turnaround by Test", "Lab Test Result", ["test_name"], [{"fn": "avg", "field": "actual_turnaround_minutes", "label": "Avg minutes"}, C], "result_date", None, "Laboratory turnaround time per test.")],
 "pmsone": [("PMS Reservations by Month", "Reservation", ["arrival_date"], [S("total_amount", "Value"), C], "arrival_date", "month", "Bookings by arrival month."),
   ("PMS Reservation Value by Property", "Reservation", ["property"], [S("total_amount", "Value"), C], "arrival_date", None, "Booking value per property."),
   ("PMS Housekeeping by Type", "Housekeeping Task", ["cleaning_type"], [C], "task_date", None, "Housekeeping workload by cleaning type.")],
 "velora_projectone": [("Project Portfolio by Status", "Project", ["status", "health"], [S("approved_budget", "Budget"), S("forecast_cost", "Forecast"), C], None, None, "Projects by status and health."),
   ("Project Cost Actuals by Category", "Project Cost Actual", ["cost_category"], [S("amount", "Cost"), C], "posting_date", None, "Actual cost by cost category."),
   ("Project Cost Actuals by Month", "Project Cost Actual", ["posting_date"], [S("amount", "Cost"), C], "posting_date", "month", "Monthly project spend."),
   ("Project Tasks by Status", "Project Task", ["project", "status"], [S("estimated_hours", "Est. hours"), S("actual_hours", "Actual hours"), C], None, None, "Task progress per project."),
   ("Project Risks by Category", "Project Risk", ["category", "status"], [{"fn": "avg", "field": "risk_score", "label": "Avg score"}, C], None, None, "Risk register by category.")],
 "velora_erp": [("ERP Sales by Customer", "Sales Invoice", ["customer_name"], [S("base_grand_total", "Sales"), S("amount_settled", "Settled"), C], "invoice_date", None, "Invoiced sales per customer."),
   ("ERP Sales by Month", "Sales Invoice", ["invoice_date"], [S("base_grand_total", "Sales"), S("base_tax_amount", "Tax"), C], "invoice_date", "month", "Monthly sales."),
   ("ERP Sales by Payment Status", "Sales Invoice", ["payment_status"], [S("base_grand_total", "Amount"), C], "invoice_date", None, "Sales invoices by payment status."),
   ("ERP Purchases by Supplier", "Purchase Invoice", ["supplier_name"], [S("base_grand_total", "Purchases"), S("amount_settled", "Settled"), C], "invoice_date", None, "Purchases per supplier."),
   ("ERP Purchases by Month", "Purchase Invoice", ["invoice_date"], [S("base_grand_total", "Purchases"), S("base_tax_amount", "Tax"), C], "invoice_date", "month", "Monthly purchases."),
   ("ERP Open Sales Orders", "Sales Order", ["document_status"], [S("grand_total", "Value"), {"fn": "avg", "field": "per_billed", "label": "Avg % billed"}, C], "document_date", None, "Sales orders by status."),
   ("ERP Open Purchase Orders", "Purchase Order", ["document_status"], [S("grand_total", "Value"), {"fn": "avg", "field": "per_received", "label": "Avg % received"}, C], "document_date", None, "Purchase orders by status."),
   ("ERP Payments by Method", "Payment", ["payment_method"], [S("amount", "Amount"), C], "payment_date", None, "Money in and out by payment method.")],
}


def main():
    idx = {}
    for f in Path("apps").rglob("doctype/*/*.json"):
        if f.stem == f.parent.name:
            d = json.loads(f.read_text()); idx.setdefault(d["name"], d)
    for pkg, items in R.items():
        base = next(Path("apps").glob(f"*/{pkg}"))
        existing = [p for p in base.rglob("report/*/") if p.is_dir() and p.name != "__pycache__"]
        rep_root = existing[0].parent if existing else None
        hub = json.loads((base / "roles_catalogue.json").read_text())
        title = next((r["name"][:-7] for r in hub if r["name"].endswith(" Viewer") and r["name"].count(" ") <= 2), None)
        roles = ["System Manager"] + ([f"{title} Viewer", f"{title} Administrator"] if title else [])
        if rep_root is None:
            mod_dirs = [p for p in base.rglob("doctype") if p.is_dir()]
            rep_root = mod_dirs[0].parent / "report"
        module = next(iter({json.loads(f.read_text()).get("module") for f in base.rglob("doctype/*/*.json") if f.stem == f.parent.name} - {None}), pkg)
        made = []
        for name, dt, gb, ms, df, bucket, desc in items:
            d = idx.get(dt)
            if not d: print("skip", name, "- no DocType", dt); continue
            have = {f["fieldname"] for f in d["fields"]}
            need = set(gb) | {m["field"] for m in ms if m.get("field")} | ({df} if df else set())
            if need - have: print("skip", name, "- missing fields", sorted(need - have)); continue
            slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
            (rep_root / slug).mkdir(parents=True, exist_ok=True); (rep_root / "__init__.py").touch(); (rep_root / slug / "__init__.py").touch()
            rd = {"name": name, "module": d.get("module", module), "type": "summary", "ref_doctype": dt, "roles": roles, "description": desc, "group_by": gb, "measures": ms}
            if df: rd["date_field"] = df
            if bucket: rd["date_bucket"] = bucket
            if pkg == "velora_schoolone" and "school" in have:
                rd["filters"] = [{"fieldname": "school", "label": "School", "fieldtype": "Link", "options": "School", "field": "school", "op": "="}]
            if df:
                rd["filters"] = rd.get("filters", []) + [{"fieldname": "from_date", "label": "From", "fieldtype": "Date", "field": df, "op": ">="}, {"fieldname": "to_date", "label": "To", "fieldtype": "Date", "field": df, "op": "<="}]
            (rep_root / slug / f"{slug}.json").write_text(json.dumps(rd, indent=1) + "\n"); made.append(name)
        if made:
            h = base / "hooks.py"; s = h.read_text(); marker = "# business-insight reports"
            hubjson = None if pkg == "carematrix" else next(base.glob("**/hub_definitions.json"), None)   # CareMatrix hubs are generated by its own build_hub_definitions.py
            if hubjson:                                                      # hubs defined in JSON: add the group there, not by mutating hooks
                hubs = json.loads(hubjson.read_text())
                target = next((x for x in hubs if x["id"] == "billing"), hubs[0])
                target["groups"] = [g for g in target["groups"] if g["name"] != "Business insight reports"] + [{"name": "Business insight reports", "doctypes": [], "reports": made}]
                hubjson.write_text(json.dumps(hubs, indent=1, ensure_ascii=False) + "\n")
            elif pkg != "carematrix" and marker not in s:
                h.write_text(s.rstrip("\n") + f"\n{marker}\nfor _hub in app_hubs[:1]:\n    _hub['groups'].append({{'name': 'Business insight reports', 'reports': {made!r}}})\n")
            print(pkg, len(made), "reports")


main()
