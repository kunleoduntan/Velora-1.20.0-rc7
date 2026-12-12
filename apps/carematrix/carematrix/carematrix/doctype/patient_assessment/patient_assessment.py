# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Patient Assessment: the nursing assessment (vital signs, GCS, pain, falls, pressure-ulcer risk, nutrition, psychosocial).

Scores are calculated from their items (Glasgow Coma Scale, MEWS, Morse falls, Braden) and the findings that need action are listed as flags.
They draw attention; they never block the nurse recording an assessment."""


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import cint

from carematrix.utils import scores
from carematrix.utils.clinical import at, bmi as calc_bmi, fill_patient_info, vital_row_alerts


class PatientAssessment(Document):
    def validate(self):
        fill_patient_info(self)
        self.assessment_datetime = at(self.assessment_date, self.assessment_time)
        self.bmi = calc_bmi(self.weight, self.height)
        self.glasgow()
        self.pain()
        self.early_warning()
        self.falls()
        self.pressure_ulcer()
        self.collect_flags()

    def glasgow(self):
        parts = (self.gcs_eye, self.gcs_verbal, self.gcs_motor)
        limits = ((self.gcs_eye, 4, "eye"), (self.gcs_verbal, 5, "verbal"), (self.gcs_motor, 6, "motor"))
        for value, top, label in limits:
            if value not in (None, "", 0) and not 1 <= cint(value) <= top:
                host.throw(_("GCS {0} must be between 1 and {1}.").format(label, top))
        if all(cint(p) for p in parts):
            self.glasgow_coma_scale = sum(cint(p) for p in parts)
        self.gcs_severity = scores.gcs_severity(self.glasgow_coma_scale) if cint(self.glasgow_coma_scale) else None

    def pain(self):
        self.pain_level = scores.pain_level(self.pain_scale) or None

    def early_warning(self):
        self.mews_score, self.mews_level = scores.mews(self.respiratory_rate, self.pulse, self.bp_systolic, self.temperature, self.avpu_response)

    def falls(self):
        if self.ambulatory_aid or self.gait or self.mental_status or cint(self.history_of_falling) or cint(self.secondary_diagnosis) or cint(self.iv_therapy):
            self.fall_risk_score = scores.morse_score(cint(self.history_of_falling), cint(self.secondary_diagnosis), self.ambulatory_aid, cint(self.iv_therapy), self.gait, self.mental_status)
            self.fall_risk_category = scores.morse_level(self.fall_risk_score)

    def pressure_ulcer(self):
        for field in ("braden_sensory", "braden_moisture", "braden_activity", "braden_mobility", "braden_nutrition"):
            if self.get(field) is not None and not 1 <= cint(self.get(field)) <= 4 and cint(self.get(field)):
                host.throw(_("{0} must be between 1 and 4.").format(host.label(self.doctype, field)))
        if cint(self.braden_friction) and not 1 <= cint(self.braden_friction) <= 3:
            host.throw(_("Friction and shear must be between 1 and 3."))
        self.braden_total_score, self.pressure_ulcer_risk = scores.braden(self.braden_sensory, self.braden_moisture, self.braden_activity, self.braden_mobility, self.braden_nutrition, self.braden_friction)

    def collect_flags(self):
        flags = vital_row_alerts({"bp_systolic": self.bp_systolic, "bp_diastolic": self.bp_diastolic, "pulse": self.pulse, "oxygen_saturation": self.oxygen_saturation,
            "respiratory_rate": self.respiratory_rate, "temperature": self.temperature})
        if self.mews_score >= 5:
            flags.append(f"MEWS {self.mews_score} ({self.mews_level}): escalate for medical review")
        if cint(self.glasgow_coma_scale) and cint(self.glasgow_coma_scale) <= 8:
            flags.append(f"GCS {self.glasgow_coma_scale}: airway at risk")
        if self.fall_risk_category == "High Risk":
            flags.append("High falls risk: apply prevention measures")
        if self.pressure_ulcer_risk in ("High Risk", "Very High Risk"):
            flags.append(f"{self.pressure_ulcer_risk} of pressure ulcer")
        if self.pain_level == "Severe":
            flags.append("Severe pain")
        if self.swallowing_ability in ("Dysphagia",):
            flags.append("Swallowing difficulty: keep nil by mouth until assessed")
        self.assessment_flags = "; ".join(flags) or None
        if flags:
            host.msgprint("<br>".join(flags), title=_("Assessment flags"), indicator="orange", alert=True)

    def on_update(self):
        if self.encounter:
            host.db.set_value("Patient Encounter", self.encounter, {"assessment_completed": 1, "assessment_reference": self.name})
