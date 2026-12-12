"""Generate branded print formats from DocType metadata. Each format uses the company's print branding (letterhead, logo, colours) and
only prints fields that have a value, so a half-filled record still prints cleanly. Re-run after changing the SPEC below."""
import json, re, sys
from pathlib import Path

SPEC = {  # package -> [(DocType, document title, signature boxes)]
    "nexestate": [("Rent Invoice", "RENT INVOICE", ["Prepared by", "Authorised by"]), ("Lease Agreement", "LEASE SUMMARY", ["Landlord / Agent", "Tenant", "Witness"]),
                  ("Landlord Settlement", "LANDLORD STATEMENT", ["Prepared by", "Approved by", "Landlord"]), ("Security Deposit", "SECURITY DEPOSIT RECEIPT", ["Received by", "Tenant"]),
                  ("Service Charge Invoice", "SERVICE CHARGE INVOICE", ["Prepared by", "Authorised by"]), ("Sales Agreement", "SALES AGREEMENT SUMMARY", ["Seller", "Buyer", "Witness"]),
                  ("Property Allocation", "ALLOCATION LETTER", ["Estate Manager", "Allottee"]), ("Utility Bill", "UTILITY BILL", ["Prepared by"]), ("Lease Renewal", "LEASE RENEWAL OFFER", ["Landlord / Agent", "Tenant"])],
    "velora_schoolone": [("School Fee Bill", "SCHOOL FEE BILL", ["Bursar", "Parent / Guardian"]), ("Report Card", "STUDENT REPORT CARD", ["Class Teacher", "Head Teacher", "Parent / Guardian"]),
                         ("Admission Offer", "ADMISSION OFFER LETTER", ["Head of School", "Parent / Guardian"]), ("Student", "STUDENT PROFILE", ["Registrar"]),
                         ("Student Fee Structure", "FEE SCHEDULE", ["Bursar"]), ("Clinic Visit", "CLINIC VISIT NOTE", ["School Nurse"]), ("Disciplinary Incident", "INCIDENT REPORT", ["Reporting Officer", "Head of School"])],
    "velora_governmentone": [("Appropriation", "APPROPRIATION WARRANT", ["Prepared by", "Accountant-General", "Authorising Officer"]), ("Budget Release", "BUDGET RELEASE ADVICE", ["Prepared by", "Approved by"]),
                             ("Commitment", "COMMITMENT / LPO", ["Prepared by", "Authorising Officer"]), ("Revenue Receipt", "REVENUE RECEIPT", ["Collector", "Payer"]),
                             ("Treasury Transfer", "TREASURY TRANSFER VOUCHER", ["Prepared by", "Checked by", "Approved by"]), ("MDA Budget", "MDA BUDGET PROPOSAL", ["Accounting Officer", "Budget Office"])],
    "velora_projectone": [("Project Charter", "PROJECT CHARTER", ["Project Manager", "Sponsor"]), ("Project Budget", "PROJECT BUDGET", ["Prepared by", "Approved by"]), ("Project Change Request", "CHANGE REQUEST", ["Requested by", "Approved by"]),
                          ("Project Closure", "PROJECT CLOSURE REPORT", ["Project Manager", "Sponsor"]), ("Project Quality Inspection", "QUALITY INSPECTION REPORT", ["Inspector", "Project Manager"]), ("Project Milestone", "MILESTONE ACCEPTANCE", ["Project Manager", "Client"])],
    "velora_erp": [("Sales Invoice", "SALES INVOICE", ["Prepared by", "Customer"]), ("Purchase Invoice", "PURCHASE INVOICE", ["Prepared by", "Approved by"]), ("Sales Order", "SALES ORDER", ["Prepared by", "Customer"]),
                   ("Purchase Order", "PURCHASE ORDER", ["Prepared by", "Authorised by", "Supplier"]), ("Sales Quotation", "QUOTATION", ["Prepared by", "Customer acceptance"]), ("Delivery Note", "DELIVERY NOTE", ["Dispatched by", "Received by"]),
                   ("Payment", "PAYMENT VOUCHER", ["Prepared by", "Approved by", "Received by"]), ("Journal Entry Voucher", "JOURNAL VOUCHER", ["Prepared by", "Checked by", "Approved by"]), ("Salary Slip", "PAYSLIP", ["Employer", "Employee"])],
    "carematrix": [("Patient Invoice", "PATIENT INVOICE", ["Cashier", "Patient"]), ("Prescription", "PRESCRIPTION", ["Prescriber"]), ("Patient Admission", "ADMISSION FORM", ["Admitting Officer", "Patient / Next of kin"]),
                   ("Patient Discharge", "DISCHARGE SUMMARY", ["Consultant", "Patient / Next of kin"]), ("Lab Test Result", "LABORATORY RESULT", ["Lab Scientist", "Pathologist"]), ("Billing Statement", "STATEMENT OF ACCOUNT", ["Billing Officer"])],
    "pmsone": [("Reservation", "RESERVATION CONFIRMATION", ["Front Desk", "Guest"]), ("PMS Group Reservation", "GROUP BOOKING CONFIRMATION", ["Sales Manager", "Group Leader"]), ("PMS Guest Deposit", "GUEST DEPOSIT RECEIPT", ["Cashier", "Guest"]),
              ("Housekeeping Task", "HOUSEKEEPING TASK SHEET", ["Housekeeper", "Supervisor"]), ("Room Inspection", "ROOM INSPECTION REPORT", ["Inspector", "Supervisor"]), ("Night Audit", "NIGHT AUDIT REPORT", ["Night Auditor", "Duty Manager"])],
    "energyone": [("Permit to Work", "PERMIT TO WORK", ["Issuer", "Receiver", "Safety Officer"]), ("HSE Incident", "INCIDENT REPORT", ["Reporting Officer", "HSE Manager"]), ("Maintenance Work Order", "MAINTENANCE WORK ORDER", ["Requested by", "Supervisor"]),
                  ("Tank Transfer Operation", "TANK TRANSFER TICKET", ["Operator", "Supervisor"]), ("Terminal Loading Operation", "LOADING TICKET", ["Loader", "Driver", "Supervisor"]), ("Regulatory Filing", "REGULATORY FILING", ["Prepared by", "Compliance Officer"])],
}
SKIP_TYPES = {"Section Break", "Column Break", "Tab Break", "Table", "JSON", "Button", "HTML", "Attach", "Attach Image"}
MONEY_HINT = re.compile(r"(total|grand|net|balance|outstanding|amount_due|payable)")


def load():
    out = {}
    for f in Path("apps").rglob("doctype/*/*.json"):
        if f.stem == f.parent.name and "node_modules" not in f.parts:
            d = json.loads(f.read_text())
            if d.get("name"): out[d["name"]] = d
    return out


def label(f):
    return f.get("label") or f["fieldname"].replace("_", " ").title()


def cell(f):
    n, t = f["fieldname"], f.get("fieldtype")
    if t in ("Currency",): return "{{ fmt_money(doc.%s) }}" % n
    if t == "Date": return "{{ formatdate(doc.%s) }}" % n
    if t == "Datetime": return "{{ formatdate(doc.%s, 'dd-MM-yyyy HH:mm') }}" % n
    if t == "Check": return "Yes"
    return "{{ doc.%s }}" % n


def build(d, docs, title, sigs):
    sections, cur = [("", [])], None
    tables = []
    for f in d.get("fields", []):
        t = f.get("fieldtype")
        if t == "Section Break":
            sections.append((f.get("label") or "", [])); continue
        if t == "Table":
            tables.append(f); continue
        if t in SKIP_TYPES or f.get("hidden") or f["fieldname"] in ("naming_series", "amended_from"): continue
        sections[-1][1].append(f)
    money = [f for s in sections for f in s[1] if f.get("fieldtype") == "Currency" and MONEY_HINT.search(f["fieldname"])]
    names = {f["fieldname"] for s in sections for f in s[1]}
    status = "status" if "status" in names else ""
    date_f = next((n for n in ("invoice_date", "posting_date", "date", "receipt_date", "issue_date", "document_date", "start_date") if n in names), "")
    o = ["<div class='pf'>", "<style>.pf{font-size:12.5px;color:#222}.pf .ttl{display:flex;justify-content:space-between;align-items:flex-end;margin:6px 0 14px}.pf .ttl h1{margin:0;font-size:22px;letter-spacing:.04em}"
         ".pf .ref{text-align:right;font-size:12px;line-height:1.6}.pf h3{margin:16px 0 6px;font-size:12.5px;text-transform:uppercase;letter-spacing:.06em;color:var(--brand);border-left:4px solid var(--brand);padding-left:8px}"
         ".pf .g{display:grid;grid-template-columns:1fr 1fr;gap:0 28px}.pf .k{display:flex;justify-content:space-between;gap:10px;padding:4px 0;border-bottom:1px dotted #ccc}.pf .k b{color:#555;font-weight:600}"
         ".pf table{width:100%;border-collapse:collapse;margin:6px 0}.pf th,.pf td{padding:6px 8px;border-bottom:1px solid #e3e3e3;text-align:left}.pf .r{text-align:right}"
         ".pf .sum{margin-top:14px;margin-left:auto;width:55%}.pf .sum div{display:flex;justify-content:space-between;padding:6px 10px;border-bottom:1px solid #e3e3e3}"
         ".pf .sum .vp-total{font-size:14px;border-radius:4px;margin-top:4px}.pf .words{font-style:italic;color:#555;margin:8px 0}"
         ".pf .sig{display:flex;gap:28px;margin-top:46px}.pf .sig div{flex:1;border-top:1px solid #333;padding-top:4px;font-size:11px;text-align:center}</style>",
         "{{ brand.header }}",
         f"<div class='ttl'><h1>{title}</h1><div class='ref'><div><b>No.</b> {{{{ doc.name }}}}</div>" + (f"{{% if doc.{date_f} %}}<div><b>Date:</b> {{{{ formatdate(doc.{date_f}) }}}}</div>{{% endif %}}" if date_f else "") +
         (f"{{% if doc.{status} %}}<div><span class='vp-chip'>{{{{ doc.{status} }}}}</span></div>{{% endif %}}" if status else "") + "</div></div>"]
    for name, fields in sections:
        fields = [f for f in fields if f["fieldname"] not in (date_f, status)]
        if not fields: continue
        if name: o.append(f"<h3>{name}</h3>")
        o.append("<div class='g'>" + "".join(f"{{% if doc.{f['fieldname']} %}}<div class='k'><b>{label(f)}</b><span>{cell(f)}</span></div>{{% endif %}}" for f in fields) + "</div>")
    for tf in tables:
        child = docs.get(tf.get("options"))
        cols = [c for c in (child or {}).get("fields", []) if c.get("fieldtype") not in SKIP_TYPES and not c.get("hidden")][:7]
        if not cols: continue
        o.append(f"<h3>{label(tf)}</h3><table><thead><tr>" + "".join(f"<th{' class=\"r\"' if c.get('fieldtype') in ('Currency','Float','Int') else ''}>{label(c)}</th>" for c in cols) + "</tr></thead><tbody>")
        o.append(f"{{% for l in doc.{tf['fieldname']} %}}<tr>" + "".join(("<td class='r'>{{ fmt_money(l.%s) }}</td>" % c["fieldname"]) if c.get("fieldtype") == "Currency" else
                 ("<td class='r'>{{ l.%s }}</td>" % c["fieldname"]) if c.get("fieldtype") in ("Float", "Int") else ("<td>{{ l.%s }}</td>" % c["fieldname"]) for c in cols) + "</tr>{% endfor %}</tbody></table>")
    if money:
        o.append("<div class='sum'>" + "".join(f"{{% if doc.{f['fieldname']} %}}<div{' class=\"vp-total\"' if i == len(money) - 1 else ''}><span>{label(f)}</span><b>{{{{ fmt_money(doc.{f['fieldname']}) }}}}</b></div>{{% endif %}}" for i, f in enumerate(money)) + "</div>")
        last = money[-1]["fieldname"]
        o.append(f"{{% if doc.{last} %}}<p class='words'>{{{{ money_in_words(doc.{last}, doc.currency or '') }}}}</p>{{% endif %}}")
    o.append("<div class='sig'>" + "".join(f"<div>{s}</div>" for s in sigs) + "</div>")
    o.append("{{ brand.footer }}</div>")
    return "\n".join(o)


def main():
    docs = load()
    for pkg, items in SPEC.items():
        base = next(Path("apps").glob(f"*/{pkg}"))
        fmts = []
        for dt, title, sigs in items:
            d = docs.get(dt)
            if not d: print("missing", dt); continue
            slug = re.sub(r"[^a-z0-9]+", "_", dt.lower()).strip("_")
            (base / "print_formats").mkdir(exist_ok=True)
            (base / "print_formats" / f"{slug}.html").write_text(build(d, docs, title, sigs), encoding="utf-8")
            fmts.append({"name": f"{dt} - Branded", "doctype": dt, "file": f"print_formats/{slug}.html", "default": True})
        if not fmts: continue
        pf = base / "print_formats.json"; pf.write_text(json.dumps(fmts, indent=1) + "\n")
        line = "print_formats = __import__('json').loads((__import__('pathlib').Path(__file__).parent / 'print_formats.json').read_text(encoding='utf-8'))\n"
        hp = base / "hooks.py"; s = hp.read_text()
        if "print_formats.json" not in s: hp.write_text(s.rstrip("\n") + "\n" + line)
        print(pkg, len(fmts), "formats")


main()
