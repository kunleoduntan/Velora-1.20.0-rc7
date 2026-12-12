# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Patient Medical History: the structured background history (conditions, surgeries, lifestyle, family, reproductive, screening) kept for a patient.

It is a living record: it is reviewed and re-dated rather than submitted. Substance use and similar answers are the patient's own sensitive disclosure:
they are shown to treating staff on the record but are never e-mailed or pushed to other records."""


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import cint, flt, getdate, now_datetime, nowdate

from carematrix.utils.clinical import age_string, bmi as calc_bmi

SCORED = ("chronic_conditions", "past_surgeries", "past_hospitalizations", "significant_illnesses", "childhood_illnesses", "smoking_status", "alcohol_consumption", "substance_use",
    "exercise_frequency", "diet_type", "living_situation", "family_conditions", "immunization_status", "last_physical_exam")
FAMILY_KEYS = {
    "family_history_diabetes": ("diabet",), "family_history_cardiac": ("heart", "cardiac", "coronary", "myocardial", "stroke"),
    "family_history_cancer": ("cancer", "carcinoma", "tumour", "tumor", "leukemia", "lymphoma"), "family_history_hypertension": ("hypertens", "high blood pressure"),
}
DATE_FIELDS = ("assessment_date", "last_physical_exam", "last_dental_exam", "last_eye_exam", "last_mammogram", "last_pap_smear", "last_colonoscopy", "lmp")


class PatientMedicalHistory(Document):
    def validate(self):
        self.fetch_patient()
        self.validate_dates()
        self.family_flags()
        self.set_completion_score()
        self.flag_risk_factors()
        self.last_updated, self.updated_by = now_datetime(), host.session.user
        self.warn_about_existing()

    def fetch_patient(self):
        p = host.db.get_value("Healthcare Patient", self.patient, ["patient_name", "date_of_birth", "gender", "blood_group", "weight", "height"], as_dict=True)
        if not p:
            return
        self.update({"patient_name": p.patient_name, "date_of_birth": p.date_of_birth, "gender": p.gender, "patient_age": age_string(p.date_of_birth), "blood_group": p.blood_group,
            "current_weight": p.weight, "current_height": p.height})
        self.current_bmi = calc_bmi(p.weight, p.height)
        self.is_female = 1 if p.gender == "Female" else cint(self.is_female)

    def validate_dates(self):
        for field in DATE_FIELDS:
            if self.get(field) and getdate(self.get(field)) > getdate(nowdate()):
                host.throw(_("{0} cannot be in the future.").format(host.label(self.doctype, field)))
        if self.next_review_date and self.assessment_date and getdate(self.next_review_date) < getdate(self.assessment_date):
            host.throw(_("The next review date cannot be before the assessment date."))
        if self.gravida is not None and self.para is not None and cint(self.para) > cint(self.gravida):
            host.throw(_("Para cannot be more than gravida."))

    def family_flags(self):
        text = " ".join((r.condition or "").lower() for r in self.family_conditions or [])
        for flag, keys in FAMILY_KEYS.items():
            self.set(flag, 1 if any(k in text for k in keys) else 0)

    def set_completion_score(self):
        filled = sum(1 for f in SCORED if (self.get(f) if f != "family_conditions" else self.family_conditions))
        self.completion_score = round(filled / len(SCORED) * 100)

    def flag_risk_factors(self):
        flags = []
        if self.smoking_status and not self.smoking_status.startswith("Never"):
            flags.append("Smoking")
        if self.alcohol_consumption == "Heavy":
            flags.append("Heavy alcohol use")
        if self.substance_use == "Current":
            flags.append("Substance use")
        if self.exercise_frequency == "Sedentary":
            flags.append("Sedentary")
        for flag, label in (("family_history_diabetes", "Family: diabetes"), ("family_history_cardiac", "Family: heart disease"), ("family_history_cancer", "Family: cancer"), ("family_history_hypertension", "Family: hypertension")):
            if cint(self.get(flag)):
                flags.append(label)
        if flt(self.current_bmi) >= 30:
            flags.append("Obesity (BMI \u2265 30)")
        self.identified_risk_factors = ", ".join(flags)

    def warn_about_existing(self):
        other = host.db.get_value("Patient Medical History", {"patient": self.patient, "name": ["!=", self.name or ""]}, "name", order_by="assessment_date desc")
        if other and self.is_new():
            host.msgprint(_("This patient already has a medical history ({0}). Consider updating that record instead of starting another.").format(other), indicator="orange")


@host.whitelist()
def get_history_completeness(patient):
    host.has_permission("Patient Medical History", "read", throw=True)
    return host.db.get_value("Patient Medical History", {"patient": patient}, ["name", "completion_score", "assessment_date as history_date"], as_dict=True, order_by="assessment_date desc")
