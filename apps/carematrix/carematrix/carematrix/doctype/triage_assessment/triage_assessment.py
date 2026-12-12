# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Triage Assessment: the nurse's first assessment of an emergency patient, deciding who is seen first.

The system SUGGESTS a category from the findings and says why; the triage nurse decides. Choosing a less urgent category than the suggestion needs a written
reason (under-triage is the dangerous error). Vital signs are required except for the sickest patients, who must never wait for a full set of numbers."""


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from datetime import timedelta

from carematrix.host import cint, get_datetime, now_datetime, strip_html

from carematrix.utils import scores
from carematrix.utils.clinical import current_practitioner, fill_patient_info, minutes_between

PAEDIATRIC_AGE = 16


class TriageAssessment(Document):
    def validate(self):
        self.fill_from_visit()
        self.patient_context()
        self.read_findings()
        self.set_category_details()
        self.triage_start_time = self.triage_start_time or now_datetime()
        self.triaged_by = self.triaged_by or current_practitioner()
        if self.arrival_datetime:
            self.triage_response_minutes = max(0, int(minutes_between(self.arrival_datetime, self.triage_start_time, 0)))

    def fill_from_visit(self):
        visit = host.db.get_value("Emergency Visit", self.emergency_visit, ["patient", "arrival_datetime", "chief_complaint"], as_dict=True)
        if not visit:
            return
        if self.patient and visit.patient != self.patient:
            host.throw(_("This emergency visit belongs to a different patient."))
        self.patient = self.patient or visit.patient
        self.arrival_datetime = visit.arrival_datetime
        if not strip_html(self.chief_complaint or "").strip():
            self.chief_complaint = visit.chief_complaint

    def patient_context(self):
        fill_patient_info(self)
        dob = host.db.get_value("Healthcare Patient", self.patient, "date_of_birth")
        if dob:
            from carematrix.carematrix.doctype.healthcare_patient.healthcare_patient import completed_years

            self.is_pediatric = 1 if completed_years(dob) < PAEDIATRIC_AGE else 0
        names = host.get_all("Patient Allergy Item", filters={"parent": self.patient, "parenttype": "Healthcare Patient", "status": "Active"}, pluck="allergen")
        self.known_allergies = ", ".join(names) if names else None

    def read_findings(self):
        """Derived scores and the suggested category. Alerts only: nothing here stops the nurse saving."""
        if cint(self.pain_score) >= 7:
            self.severe_pain = 1
        si, band = scores.shock_index(self.pulse, self.blood_pressure_systolic)
        self.shock_index, self.shock_severity = si, band
        total, _risk, _action, _red = scores.news2(self.respiratory_rate, self.spo2, cint(self.on_oxygen), self.blood_pressure_systolic, self.pulse, self.avpu_score, self.temperature)
        self.news2_proxy_score = total
        if cint(self.is_pediatric):
            self.pews_score, self.pews_risk = scores.pews(self.pulse, self.respiratory_rate, self.spo2)
        suggestion, reasons = scores.suggest_category(
            cardiac_arrest=cint(self.cardiac_arrest), respiratory_arrest=cint(self.respiratory_arrest), airway=self.airway_status, breathing=self.breathing_status, circulation=self.circulation_status,
            gcs=self.gcs_score, spo2=self.spo2, systolic=self.blood_pressure_systolic, pulse=self.pulse, resp_rate=self.respiratory_rate, temperature=self.temperature, pain=self.pain_score,
            chest_pain=cint(self.chest_pain), stroke_symptoms=cint(self.stroke_symptoms), altered_consciousness=cint(self.altered_consciousness) or (self.avpu_score not in (None, "", "Alert")),
            moderate_bleeding=cint(self.moderate_bleeding), persistent_vomiting=cint(self.persistent_vomiting))
        if not reasons and not any([self.spo2, self.blood_pressure_systolic, self.pulse, self.respiratory_rate, self.temperature]):
            suggestion = ""
        self.suggested_triage, self.suggestion_reasons = suggestion or None, "; ".join(reasons) or None

    def set_category_details(self):
        cat = self.triage_category
        if not cat:
            return
        self.triage_color, self.esi_level = scores.CATEGORY_COLOUR[cat], scores.CATEGORY_LEVEL[cat]
        self.expected_wait_time = scores.CATEGORY_WAIT_MINUTES[cat]
        self.reassessment_interval = scores.CATEGORY_REASSESS_MINUTES[cat]
        self.reassessment_required = 1 if scores.CATEGORY_RANK[cat] <= 2 else 0
        if self.suggested_triage and scores.undertriaged(cat, self.suggested_triage):
            if not strip_html(self.triage_override_reason or "").strip():
                host.throw(_("The findings suggest <b>{0}</b> ({1}) but you chose a less urgent category. Write why in 'Reason for a Less Urgent Category'.").format(self.suggested_triage, self.suggestion_reasons), title=_("Check the category"))
        if self.suicide_risk in ("Moderate", "High") or self.violence_risk == "High":
            host.msgprint(_("Safety risk recorded: keep the patient under observation."), indicator="red", alert=True)

    def on_update(self):
        self.sync_visit()

    def safety_risk(self):
        return 1 if (self.suicide_risk in ("Moderate", "High") or self.violence_risk == "High" or cint(self.isolation_required)) else 0

    def sync_visit(self):
        """The visit shows its latest triage. A re-triage to a MORE urgent category alerts the attending doctor."""
        if not self.emergency_visit:
            return
        visit = host.db.get_value("Emergency Visit", self.emergency_visit, ["triage_category", "triage_assessment", "visit_status", "attending_physician"], as_dict=True)
        if not visit:
            return
        when = get_datetime(self.triage_start_time)
        values = {"triage_assessment": self.name, "triage_category": self.triage_category, "triage_time": when, "has_safety_risk": self.safety_risk(),
            "wait_target_time": when + timedelta(minutes=scores.CATEGORY_WAIT_MINUTES[self.triage_category]) if self.triage_category else None}
        if visit.visit_status == "Arrived":
            values["visit_status"] = "Triaged"
        host.db.set_value("Emergency Visit", self.emergency_visit, values)
        if visit.triage_category and self.triage_category and scores.CATEGORY_RANK[self.triage_category] < scores.CATEGORY_RANK[visit.triage_category]:
            host.publish_realtime("carematrix_er_upgrade", {"visit": self.emergency_visit, "category": self.triage_category})
