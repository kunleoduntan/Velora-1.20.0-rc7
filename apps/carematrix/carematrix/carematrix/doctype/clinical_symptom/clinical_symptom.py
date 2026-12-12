# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Clinical Symptom: the symptom master used on the visit (with red-flag and urgency markers)."""


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import cint


def severity_band(score):
    score = cint(score)
    return "Severe" if score >= 8 else "Moderate" if score >= 5 else "Mild" if score >= 3 else "Minimal" if score >= 1 else ""


class ClinicalSymptom(Document):
    def validate(self):
        self.symptom_code = (self.symptom_code or "").upper().strip()
        if self.symptom_code and host.db.exists("Clinical Symptom", {"symptom_code": self.symptom_code, "name": ["!=", self.name or ""]}):
            host.throw(_("Symptom code {0} already exists.").format(self.symptom_code))
        if self.severity_score is not None and not 0 <= cint(self.severity_score) <= 10:
            host.throw(_("The typical severity must be between 0 and 10."))
        self.default_severity = severity_band(self.severity_score)
        self.requires_urgent_care = 1 if (cint(self.red_flag_symptom) or self.urgency_level in ("Urgent", "Emergency")) else 0


@host.whitelist()
def search_symptoms(search_term, system=None):
    host.has_permission("Clinical Symptom", "read", throw=True)
    like = f"%{search_term}%"
    filters = {"is_active": 1}
    if system:
        filters["body_system"] = system
    return host.get_list("Clinical Symptom", filters=filters, or_filters=[["symptom_name", "like", like], ["symptom_code", "like", like], ["synonyms", "like", like]],
        fields=["name", "symptom_code", "symptom_name", "body_system", "default_severity", "red_flag_symptom"], limit_page_length=25)


@host.whitelist()
def get_related_diagnoses(symptom):
    """Diagnoses whose typical-symptom text mentions this symptom. A prompt for the clinician, not a diagnosis."""
    host.has_permission("Clinical Diagnosis", "read", throw=True)
    name = host.db.get_value("Clinical Symptom", symptom, "symptom_name")
    if not name:
        return []
    return host.get_list("Clinical Diagnosis", filters={"is_active": 1, "typical_symptoms": ["like", f"%{name}%"]}, fields=["icd_10_code as icd_code", "diagnosis_name"], limit_page_length=10)
