# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Patient Encounter: one visit. The hub of the record (billing, orders, admissions and results all link to it).

Rules that matter:
  * Critical vital signs raise alerts. They NEVER stop the clinician saving the record.
  * Orders written here are placed by the shared order engine (utils/orders.py), which never orders the same thing twice.
  * Closing (submitting) the visit needs a chief complaint and a diagnosis or clinical impression.
"""
from carematrix import host
from carematrix.host import _
from datetime import datetime


from carematrix.base import CareDocument as Document
from carematrix.host import add_days, cint, flt, getdate, nowdate, nowtime, strip_html

from carematrix.utils import billing, charges, orders
from carematrix.utils.clinical import fill_blank, fill_patient_info, practitioner_name, vital_row_alerts, vital_row_problems


_ORDER_ROWS = {"Lab Test Request": ("Consultation Lab Test Item", "lab_request"), "Radiology Request": ("Consultation Radiology Item", "radiology_request"),
               "Prescription": ("Consultation Prescription Item", "prescription")}


class PatientEncounter(Document):
    def validate(self):
        info = fill_patient_info(self)
        if info:
            self.patient_sex = info.gender
        self.practitioner_name = practitioner_name(self.practitioner)
        self.fill_department()
        self.validate_appointment()
        self.calculate_duration()
        self.calculate_billing()
        self.review_vitals()
        self.set_summaries()
        self.derive_status()

    def after_insert(self):
        if self.appointment and host.db.get_value("Patient Appointment", self.appointment, "status") in ("Scheduled", "Confirmed", "Checked In"):
            host.db.set_value("Patient Appointment", self.appointment, "status", "In Progress")

    def fill_department(self):
        if self.practitioner:
            fill_blank(self, {"department": host.db.get_value("Healthcare Practitioner", self.practitioner, "department")})

    def validate_appointment(self):
        if not self.appointment:
            return
        appt = host.db.get_value("Patient Appointment", self.appointment, ["patient", "status"], as_dict=True)
        if appt and appt.patient != self.patient:
            host.throw(_("The appointment belongs to a different patient."))
        if appt and appt.status in ("Cancelled", "No Show"):
            host.throw(_("The appointment is {0}.").format(appt.status))

    def calculate_duration(self):
        if self.encounter_time and self.end_time:
            fmt = "%H:%M:%S"
            start, end = datetime.strptime(str(self.encounter_time)[:8], fmt), datetime.strptime(str(self.end_time)[:8], fmt)
            if end < start:
                host.throw(_("The end time cannot be before the start time."))
            self.encounter_duration = round((end - start).total_seconds() / 60)

    def calculate_billing(self):
        total = 0.0
        for svc in self.services_rendered or []:
            svc.amount = round(flt(svc.quantity or 1) * flt(svc.unit_price) * (1 - flt(svc.discount) / 100), 2)
            total += svc.amount
        self.total_amount = round(total, 2)

    def review_vitals(self):
        """Alert on critical readings; warn (draft) or refuse (on submit) readings that cannot be real."""
        alerts, impossible = [], []
        for row in self.vitals or []:
            alerts += vital_row_alerts(row)
            impossible += [f"Row {row.idx}: {p}" for p in vital_row_problems(row)]
        self.has_critical_vitals = 1 if alerts else 0
        self.critical_vital_summary = "; ".join(dict.fromkeys(alerts))
        if alerts:
            host.msgprint(_("Critical vital signs: {0}").format(self.critical_vital_summary), title=_("Clinical alert"), indicator="red")
        if impossible:
            message = "<br>".join(impossible)
            if self.docstatus == 1 or self.flags.in_submit:
                host.throw(_("Correct these vital signs before closing the visit:<br>{0}").format(message))
            host.msgprint(_("Please check these vital signs:<br>{0}").format(message), indicator="orange")

    def set_summaries(self):
        self.diagnosis_summary = ", ".join(dict.fromkeys(d.diagnosis_code or d.diagnosis for d in (self.diagnoses or []) if d.diagnosis))[:140]
        self.symptom_summary = ", ".join(dict.fromkeys(s.symptom_name or s.symptom for s in (self.symptoms or []) if s.symptom or s.symptom_name))[:140]

    def derive_status(self):
        if self.docstatus == 2:
            self.encounter_status = "Cancelled"
        elif self.docstatus == 1:
            self.encounter_status = "Completed"
        else:
            self.encounter_status = "Scheduled" if self.encounter_date and getdate(self.encounter_date) > getdate(nowdate()) else "In Progress"

    # ---- lifecycle -------------------------------------------------------------------------------
    def before_submit(self):
        self.flags.in_submit = True
        self.review_vitals()
        if not strip_html(self.chief_complaint or "").strip():
            host.throw(_("Record the chief complaint before closing the visit."))
        if not (self.diagnoses or strip_html(self.clinical_impression or "").strip()):
            host.throw(_("Record at least one diagnosis, or a clinical impression, before closing the visit."))

    def on_submit(self):
        self.update_patient_master()
        self.update_appointment("Completed")
        orders.place_orders(self)
        charges.safely("visit charges", lambda: charges.charge_encounter(self))

    def update_patient_master(self):
        values = {"last_visit_date": self.encounter_date, "last_visit_practitioner": self.practitioner}
        chronic = [d.diagnosis for d in self.diagnoses or [] if cint(d.is_chronic) and d.diagnosis]
        if chronic:
            existing = [x.strip() for x in (host.db.get_value("Healthcare Patient", self.patient, "chronic_conditions") or "").split(",") if x.strip()]
            values["chronic_conditions"] = ", ".join(dict.fromkeys(existing + chronic))
        host.db.set_value("Healthcare Patient", self.patient, values)

    def update_appointment(self, status):
        if self.appointment:
            host.db.set_value("Patient Appointment", self.appointment, "status", status)

    def on_cancel(self):
        self.cancel_linked_orders()
        charges.safely("remove visit charges", lambda: billing.remove_charges(self.doctype, self.name))
        self.update_appointment("Checked In")

    def cancel_linked_orders(self):
        """Cancel the orders this visit created. If any is already in progress, the visit cannot be cancelled: the clinician must deal with it first."""
        blocked = []
        for doctype in ("Lab Test Request", "Radiology Request", "Prescription"):
            for name, docstatus in host.get_all(doctype, filters={"encounter": self.name, "docstatus": ["!=", 2]}, fields=["name", "docstatus"], as_list=True):
                try:
                    doc = host.get_doc(doctype, name)
                    if docstatus == 0:
                        child, link = _ORDER_ROWS[doctype]
                        for row in host.get_all(child, filters={link: name}, pluck="name"):
                            host.db.set_value(child, row, {link: None, "order_created": 0})
                        host.delete_doc(doctype, name, ignore_permissions=True)
                    else:
                        doc.cancel()
                except Exception as e:
                    blocked.append(f"{doctype} {name}: {e}")
        if blocked:
            host.throw(_("This visit cannot be cancelled because some orders are already in progress:<br>{0}").format("<br>".join(blocked)))


@host.whitelist()
def place_pending_orders(encounter):
    """Retry any order that could not be created automatically."""
    doc = host.get_doc("Patient Encounter", encounter)
    doc.check_permission("write")
    if doc.docstatus != 1:
        host.throw(_("Close the visit first."))
    return orders.place_orders(doc)


@host.whitelist()
def get_patient_encounter_history(patient, limit=10):
    host.has_permission("Patient Encounter", "read", throw=True)
    return host.get_list(
        "Patient Encounter", filters={"patient": patient, "docstatus": 1},
        fields=["name", "encounter_date", "encounter_type", "practitioner_name as practitioner", "chief_complaint", "diagnosis_summary", "encounter_status"],
        order_by="encounter_date desc, encounter_time desc", limit_page_length=min(cint(limit) or 10, 100),
    )


@host.whitelist()
def create_followup_appointment(encounter, days=7, note=""):
    """Book a follow-up appointment. The date is a request: the front desk confirms the time."""
    enc = host.get_doc("Patient Encounter", encounter)
    enc.check_permission("write")
    host.has_permission("Patient Appointment", "create", throw=True)
    if enc.docstatus != 1:
        host.throw(_("Close the visit before booking a follow-up."))
    when = enc.follow_up_date or add_days(nowdate(), cint(days) or 7)
    appt = host.get_doc({
        "doctype": "Patient Appointment", "patient": enc.patient, "practitioner": enc.practitioner, "department": enc.department,
        "appointment_date": when, "appointment_time": "09:00:00", "appointment_type": "Follow-up", "status": "Scheduled",
        "reason_for_visit": note or _("Follow-up from visit {0}").format(enc.name),
    })
    appt.insert()
    host.db.set_value("Patient Encounter", encounter, "follow_up_appointment", appt.name)
    return appt.name


@host.whitelist()
def get_diagnosis_suggestions(query):
    host.has_permission("Clinical Diagnosis", "read", throw=True)
    like = f"%{query}%"
    return host.get_list(
        "Clinical Diagnosis", or_filters=[["diagnosis_name", "like", like], ["icd_10_code", "like", like]],
        fields=["name", "diagnosis_name", "icd_10_code as icd_code"], limit_page_length=15,
    )
