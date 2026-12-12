# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Medical Consultation: the physician's detailed clinical note for a visit (history, systems review, examination, assessment, plan).

It belongs to a Patient Encounter. Orders written here go through the same order engine as the encounter, so nothing is ordered twice.
Critical vitals alert but never block; the note is closed (submitted) by the physician and then cannot be edited, only amended."""


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import cint, flt, getdate, nowdate, strip_html, time_diff_in_seconds

from carematrix.utils import orders
from carematrix.utils.clinical import bmi as calc_bmi
from carematrix.utils.clinical import fill_blank, fill_patient_info, practitioner_name, vital_row_alerts, vital_row_problems


class MedicalConsultation(Document):
    def validate(self):
        fill_patient_info(self)
        self.fetch_practitioner_info()
        self.fill_from_encounter()
        self.validate_date()
        self.calculate_duration()
        self.review_vitals()
        self.calculate_billing()
        self.diagnosis_summary = ", ".join(dict.fromkeys(d.diagnosis_code or d.diagnosis for d in (self.diagnoses or []) if d.diagnosis))[:140]
        self.referral_required = 1 if self.referrals else 0
        self.consultation_status = "Cancelled" if self.docstatus == 2 else "Completed" if self.docstatus == 1 else "In Progress"

    def fetch_practitioner_info(self):
        self.practitioner_name = practitioner_name(self.practitioner)
        pr = host.db.get_value("Healthcare Practitioner", self.practitioner, ["department", "consultation_fee"], as_dict=True) if self.practitioner else None
        if pr:
            fill_blank(self, {"department": pr.department, "consultation_fee": pr.consultation_fee})

    def fill_from_encounter(self):
        """A consultation starts from what the visit already recorded (complaint, appointment, vitals taken at triage)."""
        enc = host.db.get_value("Patient Encounter", self.encounter, ["patient", "appointment", "department", "chief_complaint"], as_dict=True) if self.encounter else None
        if not enc:
            return
        if enc.patient != self.patient:
            host.throw(_("The encounter {0} belongs to a different patient.").format(self.encounter))
        fill_blank(self, {"appointment": enc.appointment, "department": enc.department, "chief_complaint": enc.chief_complaint})
        if self.is_new() and not self.vital_signs:
            for row in host.get_all("Consultation Vital Signs", filters={"parent": self.encounter, "parenttype": "Patient Encounter"}, fields=["*"], order_by="idx"):
                self.append("vital_signs", {k: v for k, v in row.items() if k not in ("name", "parent", "parenttype", "parentfield", "idx", "owner", "creation", "modified", "modified_by", "docstatus", "doctype")})

    def validate_date(self):
        if self.consultation_date and getdate(self.consultation_date) > getdate(nowdate()):
            host.throw(_("The consultation date cannot be in the future."))

    def calculate_duration(self):
        if self.start_time and self.end_time:
            seconds = time_diff_in_seconds(f"2000-01-01 {self.end_time}", f"2000-01-01 {self.start_time}")
            if seconds < 0:
                host.throw(_("The end time cannot be before the start time."))
            self.duration_minutes = round(seconds / 60, 1)

    def review_vitals(self):
        alerts, impossible = [], []
        for row in self.vital_signs or []:
            alerts += vital_row_alerts(row)
            impossible += [f"Row {row.idx}: {p}" for p in vital_row_problems(row)]
            row.bmi = calc_bmi(row.weight, row.height) or row.bmi
        latest = (self.vital_signs or [None])[-1]
        self.bmi = latest.bmi if latest else None
        self.has_critical_vitals = 1 if alerts else 0
        self.critical_alerts = "\n".join(dict.fromkeys(alerts))
        if alerts:
            host.msgprint(_("Critical vital signs: {0}").format("; ".join(dict.fromkeys(alerts))), title=_("Clinical alert"), indicator="red")
        if impossible:
            message = "<br>".join(impossible)
            if self.docstatus == 1 or self.flags.in_submit:
                host.throw(_("Correct these vital signs before closing the consultation:<br>{0}").format(message))
            host.msgprint(_("Please check these vital signs:<br>{0}").format(message), indicator="orange")

    def calculate_billing(self):
        self.total_amount = round(flt(self.consultation_fee), 2)
        self.tax_amount = round(self.total_amount * flt(self.tax_percent) / 100, 2)
        self.net_amount = round(self.total_amount + self.tax_amount - flt(self.discount_amount), 2)

    # ---- lifecycle -------------------------------------------------------------------------------
    def before_submit(self):
        self.flags.in_submit = True
        self.review_vitals()
        problems = []
        if not strip_html(self.chief_complaint or "").strip():
            problems.append(_("the chief complaint"))
        if not self.diagnoses:
            problems.append(_("at least one diagnosis"))
        if not (strip_html(self.clinical_impression or "").strip() or strip_html(self.treatment_plan or "").strip()):
            problems.append(_("a clinical impression or treatment plan"))
        if problems:
            host.throw(_("Record {0} before closing the consultation.").format(", ".join(problems)))

    def on_submit(self):
        orders.place_orders(self)
        if cint(self.follow_up_required) and self.follow_up_date:
            orders.task_for(self.practitioner, self.doctype, self.name, _("Follow-up due {0}: {1}").format(self.follow_up_date, self.patient_name or self.patient))


@host.whitelist()
def place_pending_orders(consultation):
    doc = host.get_doc("Medical Consultation", consultation)
    doc.check_permission("write")
    if doc.docstatus != 1:
        host.throw(_("Close the consultation first."))
    return orders.place_orders(doc)


@host.whitelist()
def get_consultation_history(patient, limit=10):
    host.has_permission("Medical Consultation", "read", throw=True)
    return host.get_list(
        "Medical Consultation", filters={"patient": patient, "docstatus": 1},
        fields=["name", "consultation_date", "practitioner_name", "diagnosis_summary", "consultation_status as status", "name as consultation_number"],
        order_by="consultation_date desc", limit_page_length=min(cint(limit) or 10, 100),
    )


@host.whitelist()
def get_diagnosis_icd_codes(search_term):
    host.has_permission("Clinical Diagnosis", "read", throw=True)
    like = f"%{search_term}%"
    return host.get_list("Clinical Diagnosis", or_filters=[["diagnosis_name", "like", like], ["icd_10_code", "like", like]], fields=["name", "diagnosis_name", "icd_10_code as icd_code"], limit_page_length=20)
