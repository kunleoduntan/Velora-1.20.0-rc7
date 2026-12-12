"""Connects each clinical source to the running bill.

A billing problem must NEVER stop clinical work: every hook here runs through safely(), which logs the failure and gives the billing officer a task instead of raising.
Each charge carries a stable line key, so posting the same source again updates its line rather than duplicating it, and cancelling removes it (or, if the invoice has been
issued, asks billing for a credit note)."""


from carematrix import host
from carematrix.host import _
from carematrix.host import add_days, cint, flt, get_datetime, getdate, now_datetime, nowdate

from carematrix.utils import billing
from carematrix.utils import billing_math as bm

SERVICE_KIND = {"Consultation": "Consultation", "Procedure": "Procedure", "Surgery": "Procedure", "Therapeutic": "Procedure", "Laboratory": "Laboratory", "Radiology": "Radiology", "Diagnostic": "Radiology",
    "Pharmacy": "Pharmacy", "Accommodation": "Room"}
URGENT = ("STAT", "Urgent", "Emergency", "ASAP")


def safely(label, fn):
    try:
        return fn()
    except Exception:
        host.log_error(title=f"Billing: {label} failed")
        try:
            billing.notify_billing(None, _("A charge could not be posted automatically ({0}). Add it to the patient's bill by hand.").format(label))
        except Exception:
            pass
        return None


def episode(patient, encounter=None):
    """Where a patient's charges belong: an active admission takes everything; otherwise the visit."""
    adm = host.db.get_value("Patient Admission", {"patient": patient, "admission_status": ["in", ["Admitted", "Under Observation"]], "docstatus": 1}, "name")
    return {"admission": adm, "encounter": None if adm else encounter}


def _insurer(patient):
    policy = billing.active_policy(patient)
    return policy["insurance_company"] if policy else None


# ------------------------------------------------------------------------------------------------------- visit
def charge_encounter(doc):
    """Consultation fee, services rendered and completed procedures for a closed visit."""
    where, insurer = episode(doc.patient, doc.name), _insurer(doc.patient)
    where["encounter"] = doc.name  # the visit's own bill; an admission still takes precedence in episode()
    base = {"patient": doc.patient, "source_doctype": doc.doctype, "source_name": doc.name, "encounter": where["encounter"], "admission": where["admission"], "practitioner": doc.practitioner,
        "service_date": doc.encounter_date, "insurer": insurer, "invoice_type": "Emergency" if doc.encounter_type == "Emergency" else None}
    fee = None
    prac = host.db.get_value("Healthcare Practitioner", doc.practitioner, ["consultation_fee", "follow_up_fee"], as_dict=True)
    if prac:
        fee = flt(prac.follow_up_fee) if (doc.visit_type == "Follow-up" and flt(prac.follow_up_fee)) else flt(prac.consultation_fee)
    if fee:
        billing.add_charge(kind="Consultation", key=doc.practitioner, description=_("Consultation: {0}").format(doc.practitioner_name or doc.practitioner), rate=fee, line_key=f"{doc.doctype}|{doc.name}|consultation", **base)
    for r in doc.services_rendered or []:
        cat = host.db.get_value("Healthcare Service", r.healthcare_service, ["service_category", "requires_preauthorization", "taxable", "tax_rate"], as_dict=True)
        billing.add_charge(kind=SERVICE_KIND.get(cat.service_category if cat else None, "Other"), key=r.healthcare_service, description=r.service_name or r.healthcare_service, qty=r.quantity or 1,
            rate=bm.money(flt(r.unit_price) * (1 - flt(r.discount) / 100)), line_key=f"{doc.doctype}|{doc.name}|svc|{r.name}", requires_authorization=cat.requires_preauthorization if cat else 0,
            taxable=cat.taxable if cat else 0, tax_rate=cat.tax_rate if cat else 0, **base)
    for r in doc.procedures or []:
        if r.status == "Completed" and r.procedure:
            billing.add_charge(kind="Procedure", key=r.procedure, description=r.procedure_name or r.procedure, line_key=f"{doc.doctype}|{doc.name}|proc|{r.name}", **base)


# ------------------------------------------------------------------------------------------------ lab and imaging
def _partner_lines(doc, kind, rows, key_field, name_field, price_field, partner_label):
    """A partner referral the hospital bills for: each test at the partner's price, plus the hospital's handling fee. A patient who pays the partner directly is not billed."""
    where = episode(doc.patient, doc.encounter)
    common = {"patient": doc.patient, "source_doctype": doc.doctype, "source_name": doc.name, "encounter": where["encounter"], "admission": where["admission"], "service_date": doc.request_date, "insurer": _insurer(doc.patient)}
    for r in rows:
        billing.add_charge(kind=kind, key=r.get(key_field), description=f"{r.get(name_field)} ({partner_label})", rate=flt(r.get(price_field)), line_key=f"{doc.doctype}|{doc.name}|{r.get(key_field)}", **common)
    if flt(doc.handling_fee):
        billing.add_charge(kind=kind, key="PARTNER-HANDLING", description=_("Handling fee: {0}").format(partner_label), rate=flt(doc.handling_fee), line_key=f"{doc.doctype}|{doc.name}|handling", **common)


def charge_lab_request(doc):
    if doc.fulfilment == "Partner Laboratory":
        if doc.payment_arrangement == "Hospital bills the patient":
            _partner_lines(doc, "Laboratory", doc.requested_tests, "lab_test", "test_name", "test_price", doc.partner_facility)
        return
    where, insurer = episode(doc.patient, doc.encounter), _insurer(doc.patient)
    for r in doc.requested_tests:
        billing.add_charge(patient=doc.patient, kind="Laboratory", key=r.lab_test, description=r.test_name or r.lab_test, source_doctype=doc.doctype, source_name=doc.name, line_key=f"{doc.doctype}|{doc.name}|{r.lab_test}",
            encounter=where["encounter"], admission=where["admission"], service_date=doc.request_date, requires_authorization=cint(doc.authorization_required) and not cint(doc.authorization_obtained),
            urgent=(r.priority or doc.priority) in URGENT, insurer=insurer)


def charge_radiology_request(doc):
    if doc.fulfilment == "Partner Imaging Centre":
        if doc.payment_arrangement == "Hospital bills the patient":
            _partner_lines(doc, "Radiology", doc.requested_examinations, "radiology_exam", "exam_name", "price", doc.partner_facility)
        return
    where, insurer = episode(doc.patient, doc.encounter), _insurer(doc.patient)
    for r in doc.requested_examinations:
        billing.add_charge(patient=doc.patient, kind="Radiology", key=r.radiology_exam, description=r.exam_name or r.radiology_exam, source_doctype=doc.doctype, source_name=doc.name,
            line_key=f"{doc.doctype}|{doc.name}|{r.radiology_exam}", encounter=where["encounter"], admission=where["admission"], service_date=doc.request_date,
            requires_authorization=cint(doc.authorization_required) and not cint(doc.authorization_obtained), urgent=(r.priority or doc.priority) in URGENT, contrast=cint(r.contrast_required), insurer=insurer)


# --------------------------------------------------------------------------------------------- pharmacy and rooms
def charge_dispensing(doc):
    where, insurer = episode(doc.patient, doc.encounter), _insurer(doc.patient)
    for r in doc.dispensed_items:
        billing.add_charge(patient=doc.patient, kind="Pharmacy", key=r.medication, description=r.medication_name or r.medication, qty=r.dispensed_quantity, rate=flt(r.unit_price), source_doctype=doc.doctype,
            source_name=doc.name, line_key=f"{doc.doctype}|{doc.name}|{r.name}", encounter=where["encounter"], admission=where["admission"], service_date=doc.dispensing_date, insurer=insurer)


def billed_room_nights(admission, stay_key):
    """Nights of one bed stay already on ISSUED invoices (interim bills lock their lines)."""
    token = f"|bed|{stay_key}|open"
    items = host.get_all("Patient Invoice Item", filters={"reference_doctype": "Patient Admission", "reference_name": admission, "parenttype": "Patient Invoice"}, fields=["parent", "line_key", "qty"])
    issued = set(host.get_all("Patient Invoice", filters={"name": ["in", sorted({i.parent for i in items}) or [""]], "docstatus": 1}, pluck="name"))
    return sum(flt(i.qty) for i in items if i.parent in issued and (i.line_key or "").endswith(token))


def bill_room_charges(admission, until=None):
    """Accommodation for each bed the patient occupied, for each started 24 hours (a transfer is billed bed by bed).

    The open bill carries only the nights NOT already on an issued (interim) bill, so a continuing stay is never charged twice. Safe to run any number of times."""
    adm = host.db.get_value("Patient Admission", admission, ["patient", "admission_date", "admission_time", "bed", "bed_daily_rate", "discharge_datetime"], as_dict=True)
    if not adm:
        return 0
    end = get_datetime(until) if until else (get_datetime(adm.discharge_datetime) if adm.discharge_datetime else now_datetime())
    stays = host.get_all("Bed Management", filters={"patient_admission": admission, "docstatus": 1, "allocation_status": ["!=", "Cancelled"]}, fields=["name", "bed", "allocated_datetime", "released_datetime"], order_by="allocated_datetime asc")
    if not stays and adm.bed:
        stays = [host._dict(name="admission", bed=adm.bed, allocated_datetime=f"{adm.admission_date} {adm.admission_time or '00:00:00'}", released_datetime=None)]
    insurer, made = _insurer(adm.patient), 0
    for s in stays:
        start, stop = get_datetime(s.allocated_datetime), get_datetime(s.released_datetime) if s.released_datetime else end
        rate = flt(host.db.get_value("Bed", s.bed, "daily_rate")) or flt(adm.bed_daily_rate)
        if rate <= 0 or stop < start:
            continue
        to_bill = bm.room_accrual(bm.room_nights(start, stop), billed_room_nights(admission, s.name))
        if to_bill <= 0:
            continue
        billing.add_charge(patient=adm.patient, kind="Room", key=s.bed, description=_("Accommodation: bed {0}").format(s.bed), qty=to_bill, rate=rate, source_doctype="Patient Admission",
            source_name=admission, line_key=f"Patient Admission|{admission}|bed|{s.name}|open", admission=admission, service_date=start.date(), invoice_type="Inpatient", insurer=insurer)
        made += 1
    return made


# ------------------------------------------------------------------------------------------------ interim bills
def last_billed_to(admission):
    """The last day covered by an issued bill for this admission (its admission date if none has been issued)."""
    rows = host.get_all("Patient Invoice", filters={"admission": admission, "docstatus": 1}, fields=["period_to", "invoice_date"])
    dates = [getdate(r.period_to or r.invoice_date) for r in rows]
    return max(dates) if dates else getdate(host.db.get_value("Patient Admission", admission, "admission_date"))


def issue_interim_invoice(admission):
    """Bring accommodation up to date and issue the admission's open bill as an interim bill. Charges made afterwards open a new bill."""
    host.has_permission("Patient Invoice", "submit", throw=True)
    bill_room_charges(admission)
    name = host.db.get_value("Patient Invoice", {"admission": admission, "docstatus": 0}, "name")
    if not name:
        host.throw(_("There is nothing on this admission's bill to issue yet."))
    inv = host.get_doc("Patient Invoice", name)
    if not any(flt(r.amount) > 0 for r in inv.invoice_items):
        host.throw(_("There is nothing on this admission's bill to issue yet."))
    issued_before = host.db.exists("Patient Invoice", {"admission": admission, "docstatus": 1})
    inv.is_interim = 1
    inv.period_from = add_days(last_billed_to(admission), 1) if issued_before else last_billed_to(admission)  # the day after the last bill, or the admission date for the first
    inv.period_to = nowdate()
    inv.save()
    inv.submit()
    return inv.name


def daily_admission_billing():
    """Daily, for every admitted patient: bring accommodation up to date; remind billing when an interim bill is due (or issue it, if switched on);
    warn when the patient's deposit will not cover the bill."""
    every, auto = cint(billing.cfg("interim_billing_days", 7)), cint(billing.cfg("auto_issue_interim_bills", 0))
    today = getdate(nowdate())
    for adm in host.get_all("Patient Admission", filters={"docstatus": 1, "admission_status": ["in", ["Admitted", "Under Observation"]]}, fields=["name", "patient"]):
        safely("accommodation", lambda a=adm: bill_room_charges(a.name))
        draft = host.db.get_value("Patient Invoice", {"admission": adm.name, "docstatus": 0}, ["name", "patient_responsibility", "subtotal"], as_dict=True)
        if not draft or not flt(draft.subtotal):
            continue
        if bm.interim_due(last_billed_to(adm.name), today, every):
            if auto:
                safely("interim bill", lambda a=adm: issue_interim_invoice(a.name))
            else:
                _remind(draft.name, _("Interim bill due for admission {0}: {1} days since the last bill.").format(adm.name, every))
        if billing.deposits_received(admission=adm.name) > 0 and billing.deposit_balance(adm.patient) < flt(draft.patient_responsibility):
            _remind(draft.name, _("The deposit held for admission {0} no longer covers the running bill: ask the family to top it up.").format(adm.name))


def _remind(invoice, text):
    """One open reminder per invoice and message: a task is not created again while the same one is still open."""
    billing.notify_billing(invoice, text)


# ------------------------------------------------------------------------------------------------------- theatre
def charge_surgery(doc):
    """Every priced part of an operation as its own line on the patient's bill (an admission takes precedence over the visit)."""
    where, insurer = episode(doc.patient), _insurer(doc.patient)
    tax = flt(doc.tax_percentage)
    base = {"patient": doc.patient, "source_doctype": doc.doctype, "source_name": doc.name, "encounter": where["encounter"], "admission": doc.admission or where["admission"],
        "practitioner": doc.primary_surgeon, "service_date": doc.surgery_date, "insurer": insurer, "taxable": 1 if tax else 0, "tax_rate": tax}
    for kind, key, label, amount in (
        ("Procedure", "SURGERY-FEE", doc.primary_procedure or _("Surgery"), doc.surgery_charges), ("Procedure", "ANAESTHESIA", _("Anaesthesia"), doc.anesthesia_charges),
        ("Room", "THEATRE", _("Operating theatre"), doc.ot_charges), ("Other", "THEATRE-CONSUMABLES", _("Theatre consumables"), doc.consumables_cost),
        ("Other", "BLOOD", _("Blood and blood products"), doc.blood_cost), ("Other", "SURGERY-OTHER", _("Other surgical costs"), doc.other_surgical_costs),
    ):
        if flt(amount):
            billing.add_charge(kind=kind, key=key, description=label, rate=flt(amount), line_key=f"{doc.doctype}|{doc.name}|{key}", **base)
    for r in doc.implants_used or []:
        if flt(r.amount):
            billing.add_charge(kind="Other", key="IMPLANT", description=_("Implant: {0}").format(r.implant_name or ""), qty=flt(r.quantity or 1), rate=flt(r.unit_cost),
                line_key=f"{doc.doctype}|{doc.name}|implant|{r.idx}", **base)
