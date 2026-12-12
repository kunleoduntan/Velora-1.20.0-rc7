"""One engine for placing the orders a clinician writes on a visit.

Both the Patient Encounter and the Medical Consultation carry order tables. Both call place_orders(), which:
  * never orders the same thing twice for one encounter (checks what is already on an active request),
  * auto-submits only what is safe to auto-submit (a lab request),
  * creates anything that still needs the doctor's input (imaging safety checks, a prescription someone else is signing) as a DRAFT and
    gives the doctor a task, and
  * never swallows a failure silently: it logs, shows it, and leaves the row un-ordered so "Place Pending Orders" can retry.
"""


from carematrix import host
from carematrix.host import _
from carematrix.host import cint, nowdate, strip_html

from carematrix.utils.clinical import current_practitioner

PRIORITY_RANK = ["Routine", "Urgent", "STAT"]


def encounter_of(doc):
    return doc.name if doc.doctype == "Patient Encounter" else doc.encounter


def indication(doc):
    """The clinical reason that goes on a request: the impression, else the chief complaint."""
    for field in ("clinical_impression", "chief_complaint"):
        text = strip_html(doc.get(field) or "").strip()
        if text:
            return text
    return ""


def _already_ordered(parent_doctype, child_doctype, link_field, encounter):
    parents = host.get_all(parent_doctype, filters={"encounter": encounter, "docstatus": ["!=", 2]}, pluck="name")
    if not parents:
        return set()
    return set(host.get_all(child_doctype, filters={"parent": ["in", parents], "parenttype": parent_doctype}, pluck=link_field))


def _highest(priorities):
    ranked = [p for p in priorities if p in PRIORITY_RANK]
    return max(ranked, key=PRIORITY_RANK.index) if ranked else "Routine"


def _mark(rows, request_name):
    for r in rows:
        r.order_created = 1
        host.db.set_value(r.doctype, r.name, {"order_created": 1, **({"lab_request": request_name} if r.doctype == "Consultation Lab Test Item" else {"radiology_request": request_name} if r.doctype == "Consultation Radiology Item" else {"prescription": request_name})})


def task_for(practitioner, doctype, name, text, priority="Medium"):
    user = host.db.get_value("Healthcare Practitioner", practitioner, "user") if practitioner else None
    if user:
        host.assign_task(user, doctype, name, text, priority)


def _guarded(label, doc, fn):
    """Run one kind of order; on failure log it, tell the clinician, leave the rows un-ordered and give them a task."""
    try:
        return fn()
    except Exception:
        host.log_error(title=f"{label} failed for {doc.doctype} {doc.name}")
        host.msgprint(_("The {0} could not be created automatically. It is still pending: use Place Pending Orders, or order it from its own screen.").format(label), indicator="red")
        task_for(doc.practitioner, doc.doctype, doc.name, _("Order pending: {0} could not be created automatically.").format(label), "High")
        return None


# ---- laboratory ---------------------------------------------------------------------------------------------------------
def place_lab_orders(doc):
    from carematrix.carematrix.doctype.lab_test_request.lab_test_request import has_inhouse_laboratory

    rows = [r for r in doc.lab_tests or [] if r.lab_test and not cint(r.order_created)]
    if not rows:
        return None
    encounter = encounter_of(doc)
    done = _already_ordered("Lab Test Request", "Consultation Lab Test Item", "lab_test", encounter)
    _mark([r for r in rows if r.lab_test in done], None)  # already on an active request: no duplicate
    fresh = [r for r in rows if r.lab_test not in done]
    if not fresh:
        return None
    values = {
        "doctype": "Lab Test Request", "patient": doc.patient, "encounter": encounter, "practitioner": doc.practitioner, "request_date": nowdate(),
        "priority": _highest(r.priority for r in fresh), "clinical_indication": indication(doc),
        "requested_tests": [{"lab_test": r.lab_test, "priority": r.priority or "Routine", "instructions": r.instructions} for r in fresh],
    }
    inhouse = has_inhouse_laboratory()
    if not inhouse:
        partner = host.db.get_single_value("CareMatrix Settings", "default_partner_laboratory")
        if not partner:
            task_for(doc.practitioner, doc.doctype, doc.name, _("This hospital sends tests to partner laboratories but no default partner is set. Place the lab request manually."), "High")
            host.msgprint(_("No default partner laboratory is set, so the lab request was not created. A task was added for you."), indicator="orange")
            return None
        values.update({"fulfilment": "Partner Laboratory", "partner_facility": partner})
    req = host.get_doc(values)
    req.insert(ignore_permissions=True)
    if inhouse:
        req.submit()
    else:  # a partner referral needs the patient's agreement, which only the clinician can confirm
        task_for(doc.practitioner, "Lab Test Request", req.name, _("Confirm the patient agrees to the partner laboratory and submit this referral."), "High")
    _mark(fresh, req.name)
    return req.name


# ---- imaging: always a draft, because the safety checks need the doctor ---------------------------------------------
def place_radiology_orders(doc):
    from carematrix.carematrix.doctype.radiology_request.radiology_request import has_inhouse_radiology

    rows = [r for r in doc.radiology_tests or [] if r.radiology_exam and not cint(r.order_created)]
    if not rows:
        return None
    encounter = encounter_of(doc)
    done = _already_ordered("Radiology Request", "Consultation Radiology Item", "radiology_exam", encounter)
    _mark([r for r in rows if r.radiology_exam in done], None)
    fresh = [r for r in rows if r.radiology_exam not in done]
    if not fresh:
        return None
    reason = indication(doc)
    if not reason:
        host.msgprint(_("Imaging was not requested: add a clinical indication (chief complaint or impression) first."), indicator="orange")
        return None
    values = {
        "doctype": "Radiology Request", "patient": doc.patient, "encounter": encounter, "requesting_practitioner": doc.practitioner, "request_date": nowdate(),
        "priority": "STAT" if any(r.priority == "STAT" for r in fresh) else "Urgent" if any(r.priority == "Urgent" for r in fresh) else "Routine",
        "clinical_indication": reason,
        "requested_examinations": [{"radiology_exam": r.radiology_exam, "priority": r.priority or "Routine", "clinical_indication": r.clinical_indication, "instructions": r.instructions} for r in fresh],
    }
    if values["priority"] == "STAT":
        values["stat_reason"] = reason
    if not has_inhouse_radiology():
        partner = host.db.get_single_value("CareMatrix Settings", "default_partner_imaging")
        if not partner:
            task_for(doc.practitioner, doc.doctype, doc.name, _("This hospital sends imaging to partner centres but no default partner is set. Place the imaging request manually."), "High")
            return None
        values.update({"fulfilment": "Partner Imaging Centre", "partner_facility": partner})
    req = host.get_doc(values)
    req.insert(ignore_permissions=True)
    task_for(doc.practitioner, "Radiology Request", req.name, _("Complete the safety checks (pregnancy, contrast, implants) and submit this imaging request."), "High")
    _mark(fresh, req.name)
    return req.name


# ---- prescription: signed by the prescriber, otherwise left as a draft for them ----------------------------------
ITEM_FIELDS = ("medication", "medication_name", "dosage", "dosage_form", "route", "frequency", "duration", "duration_unit", "quantity", "refills", "instructions", "indication")


def place_prescription(doc):
    rows = [r for r in doc.prescriptions or [] if r.medication and not cint(r.order_created)]
    if not rows:
        return None
    encounter = encounter_of(doc)
    done = _already_ordered("Prescription", "Consultation Prescription Item", "medication", encounter)
    _mark([r for r in rows if r.medication in done], None)
    fresh = [r for r in rows if r.medication not in done]
    if not fresh:
        return None
    diagnosis = next((d.diagnosis for d in doc.diagnoses or [] if d.diagnosis and d.diagnosis_type == "Primary"), None) or next((d.diagnosis for d in doc.diagnoses or [] if d.diagnosis), None)
    rx = host.get_doc({
        "doctype": "Prescription", "patient": doc.patient, "encounter": encounter, "practitioner": doc.practitioner, "prescription_date": nowdate(), "diagnosis": diagnosis,
        "consultation": doc.name if doc.doctype == "Medical Consultation" else None,
        "patient_instructions": doc.get("patient_instructions"),
        "prescription_items": [{f: r.get(f) for f in ITEM_FIELDS} for r in fresh],
    })
    rx.insert(ignore_permissions=True)
    if current_practitioner() == doc.practitioner:
        try:  # the prescriber signing the visit is the prescriber signing the prescription
            rx.submit()
        except host.ValidationError as e:
            host.msgprint(_("The prescription was saved as a draft because it needs your attention: {0}").format(str(e)), indicator="orange")
            task_for(doc.practitioner, "Prescription", rx.name, _("Review and sign this prescription."), "High")
    else:
        task_for(doc.practitioner, "Prescription", rx.name, _("Review and sign this prescription."), "High")
    _mark(fresh, rx.name)
    return rx.name


def place_orders(doc):
    """Place every pending order on a visit document. Returns what was created."""
    made = {
        "lab": _guarded(_("lab request"), doc, lambda: place_lab_orders(doc)),
        "radiology": _guarded(_("imaging request"), doc, lambda: place_radiology_orders(doc)),
        "prescription": _guarded(_("prescription"), doc, lambda: place_prescription(doc)),
    }
    names = [v for v in made.values() if v]
    if names:
        host.msgprint(_("Orders created: {0}").format(", ".join(names)), alert=True, indicator="green")
    return made
