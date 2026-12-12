"""Hospital billing: charge capture, prices, insurance cover, and the hand-off to VeloraERP accounting.

How money moves:
  1. Every source of a charge (visit, lab, imaging, pharmacy, theatre, bed) calls add_charge(). It posts ONE line, once, to the open Patient Invoice for that
     patient's episode (admission, encounter or emergency visit). Calling it again for the same line updates it; it never duplicates.
  2. The cashier reviews the running bill. Submitting it works out the insurer's and patient's shares from the patient's Health Insurance Policy and creates
     VeloraERP Sales Invoices: one to the patient (their share) and one to the insurer (theirs).
  3. Payments are VeloraERP Receipts. Paid and outstanding on the Patient Invoice are READ BACK from the Sales Invoices, never typed.
"""


from carematrix import host, policy
from carematrix import catalogue, ledger
from carematrix.host import _
from carematrix.host import add_days, cint, flt, getdate, nowdate

from carematrix.utils import billing_math as bm

KIND_ACCOUNT = {"Consultation": "consultation_income_account", "Laboratory": "lab_income_account", "Radiology": "radiology_income_account", "Pharmacy": "pharmacy_income_account",
    "Procedure": "procedure_income_account", "Room": "room_income_account"}
# policy exclusion category -> the kinds of charge it removes from cover
EXCLUSION_KINDS = {"Consultation": ("Consultation",), "Laboratory": ("Laboratory",), "Radiology": ("Radiology",), "Pharmacy": ("Pharmacy",), "Procedure": ("Procedure",), "Surgery": ("Procedure",), "Nursing": ("Room",)}
EMERGENCY_EXCLUSION = "Emergency"
# kind -> (child price table, key field, normal-rate fields in order, urgent field, contrast field)
PRICE_TABLES = {
    "Consultation": ("Healthcare Price List Item", "healthcare_service", ("rate",), None, None),
    "Service": ("Healthcare Price List Item", "healthcare_service", ("rate",), None, None),
    "Laboratory": ("Healthcare Price List Lab Item", "lab_test", ("discounted_rate", "standard_rate"), "urgent_rate", None),
    "Radiology": ("Healthcare Price List Radiology Item", "radiology_exam", ("discounted_rate", "standard_rate"), "urgent_rate", "with_contrast_rate"),
    "Pharmacy": ("Healthcare Price List Medication Item", "medication_name", ("discounted_price", "unit_price"), None, None),
    "Procedure": ("Healthcare Price List Procedure Item", "procedure", ("discounted_rate", "standard_rate"), None, None),
}
BENEFIT_LIMIT_FIELDS = {"Inpatient": ("inpatient_limit", "inpatient_used"), "Outpatient": ("outpatient_limit", "outpatient_used"), "Maternity": ("maternity_limit", "maternity_used"),
    "Dental": ("dental_limit", "dental_used"), "Optical": ("optical_limit", "optical_used")}
INVOICE_TYPE_CATEGORY = {"Inpatient": "Inpatient", "Surgery": "Inpatient", "Outpatient": "Outpatient", "Emergency": "Outpatient", "Diagnostics": "Outpatient"}
CATALOGUE = {  # kind -> (DocType, rate field)
    "Service": ("Healthcare Service", "standard_rate"), "Laboratory": ("Lab Test Master", "standard_rate"), "Radiology": ("Radiology Examination", "standard_rate"),
    "Pharmacy": ("Healthcare Medication", "selling_price"), "Procedure": ("Medical Procedure", "standard_charge"), "Package": ("Healthcare Package", "package_rate"), "Room": ("Bed", "daily_rate"),
}


def cfg(field, default=None):
    value = host.db.get_single_value("CareMatrix Settings", field)
    return default if value in (None, "") else value


def auto_billing_enabled():
    value = host.db.get_single_value("CareMatrix Settings", "enable_auto_billing")
    return True if value in (None, "") else bool(cint(value))


# ------------------------------------------------------------------------------------------------------------ prices
def _price_lists(insurer, on):
    on = getdate(on or nowdate())
    rows = host.get_all("Healthcare Price List", filters={"docstatus": 1, "status": "Active"}, fields=["name", "applicable_to", "insurance_company", "is_default", "effective_from", "effective_to"])
    live = [r for r in rows if (not r.effective_from or getdate(r.effective_from) <= on) and (not r.effective_to or on <= getdate(r.effective_to))]
    specific = [r.name for r in live if insurer and r.insurance_company == insurer]
    general = [r.name for r in live if cint(r.is_default) and r.applicable_to == "All Patients"]
    return specific + general


def price_for(kind, key, insurer=None, on=None, urgent=False, contrast=False):
    """(rate, where it came from). The insurer's price list wins, then the default list, then the catalogue."""
    table = PRICE_TABLES.get(kind)
    if table and key:
        child, key_field, normal, urgent_field, contrast_field = table
        lists = _price_lists(insurer, on)
        if lists:
            rows = host.get_all(child, filters={"parent": ["in", lists], "parenttype": "Healthcare Price List", key_field: key}, fields=["parent", *{f for f in (*normal, urgent_field, contrast_field) if f}])
            for plist in lists:
                for r in rows:
                    if r.parent != plist:
                        continue
                    wanted = (urgent_field if urgent else None) or (contrast_field if contrast else None)
                    for field in ([wanted] if wanted else []) + list(normal):
                        if flt(r.get(field)) > 0:
                            return flt(r.get(field)), plist
    return catalogue_rate(kind, key), "Catalogue"


def catalogue_rate(kind, key):
    if kind == "Consultation":
        return flt(host.db.get_value("Healthcare Practitioner", key, "consultation_fee")) if key else 0.0
    doctype, field = CATALOGUE.get(kind, (None, None))
    return flt(host.db.get_value(doctype, key, field)) if (doctype and key) else 0.0


# --------------------------------------------------------------------------------------------------------- insurance
def benefit_category(invoice_type, chosen=None):
    """Which of a policy's category limits a bill counts against: the one chosen on the bill, else by the type of bill."""
    return chosen or INVOICE_TYPE_CATEGORY.get(invoice_type, "Outpatient")


def active_policy(patient, on=None, category=None):
    """The patient's usable Health Insurance Policy (primary first) as the dict the cover rules need, or None."""
    on = getdate(on or nowdate())
    rows = host.get_all("Health Insurance Policy", filters={"patient": patient, "docstatus": 1, "policy_status": "Active"},
        fields=["name", "insurance_company", "policy_number", "start_date", "expiry_date", "coverage_percentage", "copay_percentage", "remaining_benefit", "annual_benefit_limit",
            "preauthorization_required", "general_waiting_days", "is_primary", "capitated", "pharmacy_limit", "pharmacy_used", *[f for pair in BENEFIT_LIMIT_FIELDS.values() for f in pair]])
    rows = [r for r in rows if r.start_date and r.expiry_date and getdate(r.start_date) <= on <= getdate(r.expiry_date)]
    if not rows:
        return None
    rows.sort(key=lambda r: (not cint(r.is_primary), -getdate(r.start_date).toordinal()))  # primary first, then the most recently started
    r = rows[0]
    excluded = set()
    for e in host.get_all("Health Insurance Policy Exclusion", filters={"parent": r.name, "parenttype": "Health Insurance Policy"}, fields=["service_category", "effective_from"]):
        if not e.effective_from or getdate(e.effective_from) <= on:
            excluded.update(EXCLUSION_KINDS.get(e.service_category, ()))
    remaining = None if not flt(r.annual_benefit_limit) else flt(r.remaining_benefit if r.remaining_benefit not in (None, "") else r.annual_benefit_limit)  # no annual limit = no cap
    waiting_ends = add_days(r.start_date, cint(r.general_waiting_days)) if cint(r.general_waiting_days) else None
    cat_remaining, kind_remaining = None, {}
    if category in BENEFIT_LIMIT_FIELDS:
        limit_field, used_field = BENEFIT_LIMIT_FIELDS[category]
        if flt(r.get(limit_field)):
            cat_remaining = max(0.0, flt(r.get(limit_field)) - flt(r.get(used_field)))
    if flt(r.pharmacy_limit):
        kind_remaining["Pharmacy"] = max(0.0, flt(r.pharmacy_limit) - flt(r.pharmacy_used))
    return {"name": r.name, "insurance_company": r.insurance_company, "policy_number": r.policy_number, "coverage_percentage": flt(r.coverage_percentage), "copay_percentage": flt(r.copay_percentage),
        "excluded_categories": excluded, "remaining_benefit": remaining, "waiting_ends": getdate(waiting_ends) if waiting_ends else None, "preauthorization_required": bool(cint(r.preauthorization_required)),
        "category_remaining": cat_remaining, "category_name": (category or "category").lower(), "kind_remaining": kind_remaining,
        "capitated": bool(cint(r.capitated)), "capitated_kinds": set(host.get_all("HMO Capitated Category", filters={"parent": r.insurance_company, "parenttype": "Healthcare Insurance Company"}, pluck="kind")) if cint(r.capitated) else set()}


def insurer_default_policy(insurer):
    """A patient with an insurer's card but no policy on file: the insurer's standard cover, flagged unverified."""
    row = host.db.get_value("Healthcare Insurance Company", insurer, ["default_coverage_percentage", "default_copay_percentage"], as_dict=True)
    if not row or not flt(row.default_coverage_percentage):
        return None
    return {"name": None, "insurance_company": insurer, "policy_number": None, "coverage_percentage": flt(row.default_coverage_percentage), "copay_percentage": flt(row.default_copay_percentage),
        "excluded_categories": set(), "remaining_benefit": None, "waiting_ends": None, "preauthorization_required": False}


def refresh_utilisation(policy):
    """Benefit used on a policy, overall and by category, recomputed from its submitted, uncancelled invoices under a row lock, so it can never drift."""
    if not policy:
        return None
    row = host.db.get_value("Health Insurance Policy", policy, ["annual_benefit_limit"], as_dict=True, for_update=True)
    invoices = host.get_all("Patient Invoice", filters={"health_insurance_policy": policy, "docstatus": 1}, fields=["name", "insurance_coverage", "invoice_date", "invoice_type", "benefit_category"], order_by="invoice_date asc")
    used = bm.money(sum(flt(i.insurance_coverage) for i in invoices))
    values = {"total_utilized": used, "total_claims_count": len([i for i in invoices if flt(i.insurance_coverage) > 0])}
    by_category = {}
    for i in invoices:
        cat = benefit_category(i.invoice_type, i.benefit_category)
        by_category[cat] = by_category.get(cat, 0.0) + flt(i.insurance_coverage)
    for cat, (_limit, used_field) in BENEFIT_LIMIT_FIELDS.items():
        values[used_field] = bm.money(by_category.get(cat, 0.0))
    pharmacy = 0.0
    if invoices:
        pharmacy = sum(flt(r.insurance_amount) for r in host.get_all("Patient Invoice Item", filters={"parent": ["in", [i.name for i in invoices]], "parenttype": "Patient Invoice", "kind": "Pharmacy"}, fields=["insurance_amount"]))
    values["pharmacy_used"] = bm.money(pharmacy)
    if invoices:
        values.update({"last_claim_date": invoices[-1].invoice_date, "last_claim_amount": flt(invoices[-1].insurance_coverage)})
    if flt(row.annual_benefit_limit):
        values.update({"remaining_benefit": max(0.0, bm.money(flt(row.annual_benefit_limit) - used)), "utilization_percentage": round(min(used / flt(row.annual_benefit_limit) * 100, 100), 1)})
    host.db.set_value("Health Insurance Policy", policy, values)
    return used


# ---------------------------------------------------------------------------------------------------------- deposits
def customer_of(patient):
    return host.db.get_value("Healthcare Patient", patient, "customer")


def deposits_held(patient):
    """The patient's deposit ledger from CareMatrix's own records: what was taken, refunded and already applied to a bill."""
    paid = lambda purposes: sum(flt(p) for p in host.get_all("Patient Payment", filters={"patient": patient, "purpose": ["in", purposes], "docstatus": 1, "payment_status":"Completed"}, pluck="payment_amount"))
    taken = paid(["Admission Deposit", "Appointment Deposit", "Advance Payment"])
    refunded = paid(["Deposit Refund"])
    used = sum(flt(a) for a in host.get_all("Patient Invoice", filters={"patient": patient, "docstatus": 1}, pluck="advance_applied"))
    return taken, refunded, used


def deposit_balance(patient):
    """Money the hospital is holding for this patient, not yet used on a bill."""
    if not ledger.integrated():
        customer = customer_of(patient)
        return float(ledger.local.balance(customer)) if customer else 0.0
    taken, refunded, used = deposits_held(patient)
    # Pending refunds reserve funds; never allow another refund/automatic allocation to use them.
    pending = sum(flt(r.payment_amount) for r in host.get_all("Patient Payment", filters={"patient":patient,"purpose":"Deposit Refund","docstatus":1,"payment_status":"Pending"},fields=["payment_amount"]))
    return bm.money(max(taken - refunded - used - pending, 0))


def deposits_received(*, admission=None, appointment=None):
    """Deposits taken for an admission or an appointment, less any already refunded."""
    field, value = ("admission", admission) if admission else ("appointment", appointment)
    purpose = "Admission Deposit" if admission else "Appointment Deposit"
    taken = sum(flt(p) for p in host.get_all("Patient Payment", filters={field: value, "purpose": purpose, "docstatus": 1, "payment_status":"Completed"}, pluck="payment_amount"))
    refunded = sum(flt(p) for p in host.get_all("Patient Payment", filters={field: value, "purpose": "Deposit Refund", "docstatus": 1, "payment_status":"Completed"}, pluck="payment_amount")) if admission else 0.0
    return bm.money(taken - refunded)


def admission_deposit_required(admission_doc):
    """The deposit to ask for on an admission, from the settings and the patient's cover."""
    enabled = bool(cint(cfg("require_admission_deposit", 0)))
    policy = active_policy(admission_doc.patient, admission_doc.admission_date) if (enabled and admission_doc.admission_date) else None
    emergency = admission_doc.admission_type == "Emergency" or admission_doc.admission_source == "Emergency Department"
    return bm.deposit_required(cfg("admission_deposit_amount", 0), emergency=emergency, enabled=enabled, insured=bool(policy or admission_doc.insurance_company),
        coverage_percentage=(policy or {}).get("coverage_percentage") or flt(admission_doc.insurance_coverage_percentage), authorized=bool(cint(admission_doc.authorization_obtained)))


def appointment_deposit_required(patient, on=None):
    """Appointment deposits are for self-paying patients: a patient with active cover pays their co-payment at the visit."""
    enabled = bool(cint(cfg("require_appointment_deposit", 0)))
    return bm.deposit_required(cfg("deposit_amount", 0), enabled=enabled, insured=bool(enabled and active_policy(patient, on)), coverage_percentage=100, authorized=True)


# ------------------------------------------------------------------------------------------------------- items & lines
def ensure_item(kind, code, name):
    """The ERP Inventory Item a charge is billed on: the medicine's stock item, or a service item created once in the ERP (see carematrix/catalogue.py)."""
    return catalogue.item_for(kind, code, name)


def merge_charge(rows, new):
    """Put a charge into a list of invoice-line dicts: the same line_key updates the existing line; otherwise it is appended. Returns (rows, action)."""
    for r in rows:
        if r.get("line_key") and r["line_key"] == new["line_key"]:
            r.update({k: v for k, v in new.items() if k != "line_key"})
            return rows, "updated"
    rows.append(new)
    return rows, "added"


def _open_invoice(patient, encounter, admission, emergency_visit):
    for field, value in (("admission", admission), ("encounter", encounter), ("emergency_visit", emergency_visit)):
        if value:
            name = host.db.get_value("Patient Invoice", {"patient": patient, field: value, "docstatus": 0}, "name")
            return host.get_doc("Patient Invoice", name) if name else None
    name = host.db.get_value("Patient Invoice", {"patient": patient, "docstatus": 0, "admission": ["is", "not set"], "encounter": ["is", "not set"], "emergency_visit": ["is", "not set"]}, "name")
    return host.get_doc("Patient Invoice", name) if name else None


def add_charge(*, patient, kind, key, description, source_doctype, source_name, qty=1, rate=None, line_key=None, encounter=None, admission=None, emergency_visit=None, practitioner=None,
        service_date=None, requires_authorization=0, taxable=0, tax_rate=0, invoice_type=None, urgent=False, contrast=False, insurer=None):
    """Post one charge to the patient's open invoice for the episode. Safe to call repeatedly for the same line."""
    if not auto_billing_enabled() or flt(qty) <= 0:
        return None
    if rate is None:
        rate, _where = price_for(kind, key, insurer, service_date, urgent, contrast)
    if flt(rate) <= 0:
        return None  # nothing to charge (a free or unpriced service); price it in the catalogue to bill it
    item_code = ensure_item(kind, key or kind, description)
    item_group, item_uom = catalogue.details(item_code)
    row = {"item_code": item_code, "item_group": item_group, "item_name": (description or key)[:140], "description": description, "service_date": getdate(service_date or nowdate()),
        "practitioner": practitioner, "reference_doctype": source_doctype, "reference_name": source_name, "qty": flt(qty), "uom": item_uom, "rate": flt(rate), "kind": kind,
        "item_key": key, "line_key": line_key or f"{source_doctype}|{source_name}|{key}", "requires_authorization": cint(requires_authorization), "taxable": cint(taxable), "tax_rate": flt(tax_rate),
        "is_billable": 1, "billing_status": "Pending"}
    inv = _open_invoice(patient, encounter, admission, emergency_visit)
    if inv is None:
        inv = host.get_doc({"doctype": "Patient Invoice", "patient": patient, "invoice_date": nowdate(), "invoice_type": invoice_type or ("Inpatient" if admission else "Emergency" if emergency_visit else "Outpatient"),
            "admission": admission, "encounter": encounter, "emergency_visit": emergency_visit, "invoice_items": [row]})
        inv.insert(ignore_permissions=True)
        return inv.name
    existing = [dict(r.as_dict()) for r in inv.invoice_items]
    _rows, action = merge_charge(existing, row)
    if action == "updated":
        target = next(r for r in inv.invoice_items if r.line_key == row["line_key"])
        target.update({k: v for k, v in row.items() if k != "line_key"})
    else:
        inv.append("invoice_items", row)
    inv.save(ignore_permissions=True)
    return inv.name


def remove_charges(source_doctype, source_name):
    """Take a source's charges off the bill (it was cancelled). A draft bill is edited; a bill already issued is left alone and billing is told to raise a credit note."""
    removed, issued = 0, set()
    for r in host.get_all("Patient Invoice Item", filters={"reference_doctype": source_doctype, "reference_name": source_name, "parenttype": "Patient Invoice"}, fields=["name", "parent"]):
        inv = host.get_doc("Patient Invoice", r.parent)
        if inv.docstatus == 0:
            inv.invoice_items = [i for i in inv.invoice_items if i.name != r.name]
            if inv.invoice_items:
                inv.save(ignore_permissions=True)
            else:
                host.delete_doc("Patient Invoice", inv.name, ignore_permissions=True)
            removed += 1
        else:
            issued.add(r.parent)
    for invoice in sorted(issued):
        notify_billing(invoice, _("{0} {1} was cancelled but is already on issued invoice {2}: a credit note is needed.").format(source_doctype, source_name, invoice))
    return {"removed": removed, "issued": sorted(issued)}


def notify_billing(reference_invoice, text):
    host.assign_task(policy.users_for("notify.billing", limit=3), "Patient Invoice", reference_invoice, text, "High")
    host.msgprint(text, indicator="orange", alert=True)


# --------------------------------------------------------------------------------------------------- VeloraERP hand-off
def _customer_for_patient(patient):
    customer = host.db.get_value("Healthcare Patient", patient, "customer")
    if customer:
        return customer
    return host.get_doc("Healthcare Patient", patient).make_customer()  # internal: a cashier needs this without edit rights on the patient


def customer_for_insurer(insurer):
    customer = host.db.get_value("Healthcare Insurance Company", insurer, "customer")
    if customer:
        return customer
    customer = ledger.ensure_customer(f"HMO-{insurer}", insurer, "Company")
    host.db.set_value("Healthcare Insurance Company", insurer, "customer", customer)
    return customer


def invoice_accounts():
    return {kind: cfg(field) for kind, field in KIND_ACCOUNT.items()}


def sync_invoice_payment(invoice_name):
    """Read what has been paid from the Sales Invoices (VeloraERP is the book of record) and update the Patient Invoice."""
    inv = host.db.get_value("Patient Invoice", invoice_name, ["docstatus", "sales_invoice", "insurer_sales_invoice", "patient_responsibility", "insurance_coverage", "due_date"], as_dict=True)
    if not inv or inv.docstatus != 1:
        return None
    patient_out = ledger.outstanding(inv.sales_invoice) if inv.sales_invoice else 0.0
    insurer_out = ledger.outstanding(inv.insurer_sales_invoice) if inv.insurer_sales_invoice else 0.0
    paid = bm.money(max(flt(inv.patient_responsibility) - patient_out, 0))
    values = {"paid_amount": paid, "outstanding_amount": bm.money(patient_out), "insurer_outstanding": bm.money(insurer_out),
        "payment_status": "Paid" if patient_out <= 0.005 and flt(inv.patient_responsibility) > 0 else "Partially Paid" if paid > 0 else "Unpaid"}
    if ledger.integrated():
        from carematrix.erp_deposits import allocated_to
        values["advance_applied"] = float(allocated_to(inv.sales_invoice))
    everything_out = patient_out + insurer_out
    overdue = inv.due_date and getdate(inv.due_date) < getdate(nowdate()) and everything_out > 0.005
    values["invoice_status"] = "Paid" if everything_out <= 0.005 else "Overdue" if overdue else "Partially Paid" if (paid > 0 or (flt(inv.insurance_coverage) > 0 and insurer_out < flt(inv.insurance_coverage))) else "Submitted"
    host.db.set_value("Patient Invoice", invoice_name, values)
    return values
