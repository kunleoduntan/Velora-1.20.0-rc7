# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import cint

from carematrix.utils.clinical import bmi as calc_bmi
from carematrix.utils.clinical import fill_blank, fill_patient_info, notify_practitioner, roman

# system-review checkboxes: (field, label)
SYSTEMS = [
    ("cardiovascular_normal", "Cardiovascular"),
    ("respiratory_normal", "Respiratory"),
    ("gi_normal", "GI / Abdomen"),
    ("renal_normal", "Renal"),
    ("hepatic_normal", "Hepatic"),
    ("neurological_normal", "Neurological"),
    ("haematological_normal", "Haematological"),
    ("musculoskeletal_normal", "Musculoskeletal"),
]


class PreOperativeAssessment(Document):
    def validate(self):
        fill_patient_info(self, with_biometrics=True)
        self.fill_from_patient_and_booking()
        self.calculate_bmi()
        self.review_systems()
        self.calculate_asa()
        self.suggest_clearance()

    def fill_from_patient_and_booking(self):
        info = host.db.get_value("Healthcare Patient", self.patient, ["weight", "height"], as_dict=True) if self.patient else None
        if info:
            fill_blank(self, {"weight": info.weight, "height": info.height})
        if self.ot_booking:
            bk = host.db.get_value(
                "OT Booking",
                self.ot_booking,
                ["patient", "operation_theatre", "scheduled_date", "primary_surgeon", "planned_procedure", "anesthesia_type"],
                as_dict=True,
            )
            if bk:
                fill_blank(
                    self,
                    {
                        "patient": bk.patient,
                        "operation_theatre": bk.operation_theatre,
                        "surgery_date": bk.scheduled_date,
                        "surgeon": bk.primary_surgeon,
                        "planned_surgery": bk.planned_procedure,
                        "planned_anesthesia": bk.anesthesia_type,
                    },
                )

    def calculate_bmi(self):
        self.bmi = calc_bmi(self.weight, self.height)
        if not self.bmi:
            self.obesity_class, self.is_obese = "", 0
            return
        self.is_obese = 1 if self.bmi >= 30 else 0
        for limit, label in ((40, "Class III (Morbidly Obese)"), (35, "Class II (Severely Obese)"), (30, "Class I (Obese)"), (25, "Overweight")):
            if self.bmi >= limit:
                self.obesity_class = label
                break
        else:
            self.obesity_class = "Normal / Underweight"

    def review_systems(self):
        """Systems left unticked are flagged abnormal, but only once the review is marked complete."""
        if not cint(self.systems_review_completed):
            self.systems_reviewed_count, self.abnormal_systems = 0, ""
            return
        self.systems_reviewed_count = len(SYSTEMS)
        self.abnormal_systems = ", ".join(label for field, label in SYSTEMS if not cint(self.get(field)))

    def calculate_asa(self):
        """Suggested ASA physical status from the recorded comorbidities (the anaesthetist confirms it)."""
        score = 1
        if cint(self.has_moribund_condition) or cint(self.organ_failure):
            score = 5
        elif cint(self.has_life_threatening_condition):
            score = 4
        elif any(cint(self.get(f)) for f in ("has_diabetes", "has_hypertension", "has_copd", "has_heart_failure", "has_ckd", "has_liver_disease")):
            score = 3
        elif any(cint(self.get(f)) for f in ("has_controlled_diabetes", "has_controlled_hypertension", "is_obese", "is_smoker")):
            score = 2
        self.asa_physical_status = score
        self.asa_class = roman(score) + ("E" if cint(self.is_emergency) else "")
        if not self.asa_classification:
            self.asa_classification = f"ASA {roman(score)}"

    def suggest_clearance(self):
        """A suggestion only. The responsible clinician must choose Medical Clearance."""
        abnormal = len([s for s in (self.abnormal_systems or "").split(",") if s.strip()])
        asa = cint(self.asa_physical_status)
        if asa >= 4 or abnormal >= 3:
            self.suggested_clearance = "Not Cleared: needs optimisation"
        elif asa == 3 or abnormal >= 1:
            self.suggested_clearance = "Cleared with Conditions"
        else:
            self.suggested_clearance = "Cleared"

    def before_submit(self):
        if not cint(self.informed_consent_obtained):
            host.throw(_("Informed consent must be obtained before the pre-operative assessment is submitted."))
        if not self.medical_clearance:
            host.throw(_("Select Medical Clearance (cleared / cleared with conditions / not cleared) before submitting."))

    def on_submit(self):
        if self.ot_booking:
            host.db.set_value(
                "OT Booking",
                self.ot_booking,
                {"preoperative_assessment_done": 1, "consent_obtained": cint(self.informed_consent_obtained)},
            )
        if self.surgeon:
            notify_practitioner(
                self.surgeon,
                _("Pre-op assessment: {0} | {1}").format(self.patient_name, self.medical_clearance),
                _("<p>Pre-operative assessment completed for <b>{0}</b>:</p><ul><li>Clearance: {1}</li><li>ASA class (calculated): {2}</li><li>BMI: {3}</li><li>Abnormal systems: {4}</li><li>Special preparations: {5}</li></ul>").format(
                    self.patient_name, self.medical_clearance, self.asa_class, self.bmi or "-",
                    self.abnormal_systems or _("None"), host.strip_html(self.special_preparations or "") or _("None"),
                ),
            )


@host.whitelist()
def get_assessment_checklist():
    """Standard pre-op assessment checklist items."""
    host.has_permission("Pre Operative Assessment", "read", throw=True)
    return {
        "Investigations": [
            "Full Blood Count", "Renal Function Tests", "Liver Function Tests", "Coagulation Profile (PT, aPTT)",
            "Blood Group & Cross-match", "Random Blood Glucose", "ECG (40 years and over / cardiac)", "Chest X-Ray",
            "Echocardiogram (if indicated)", "Pulmonary Function Tests (if indicated)",
        ],
        "Consent & Documentation": [
            "Surgical Consent Form signed", "Anaesthesia Consent Form signed", "Blood Transfusion Consent (if required)",
            "Privacy Form signed", "Identity verified with 2 identifiers",
        ],
        "Preparation Orders": [
            "NPO instructions given (6h solid, 2h clear fluids)", "Pre-operative medications prescribed",
            "Anti-hypertensive medications reviewed", "Anticoagulant management plan", "Antibiotic prophylaxis ordered",
            "VTE prophylaxis ordered", "Bowel preparation (if indicated)",
        ],
    }
