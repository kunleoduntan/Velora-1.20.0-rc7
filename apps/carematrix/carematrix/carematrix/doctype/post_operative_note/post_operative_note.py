# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import cint, flt, get_datetime

from carematrix.utils.clinical import fill_blank, fill_patient_info, notify_practitioner

# Alert thresholds. These are decision-support flags for clinicians, not diagnoses.
SPO2_LOW = 94
SBP_LOW, SBP_HIGH = 90, 180
HR_LOW, HR_HIGH = 50, 120
TEMP_LOW, TEMP_HIGH = 35.5, 38.5


class PostOperativeNote(Document):
    def validate(self):
        self.fetch_surgery_info()
        self.validate_recovery_times()
        self.calculate_aldrete_and_pain()
        self.assess_complications()
        self.determine_transfer_readiness()
        self.set_recovery_status()

    def fetch_surgery_info(self):
        if not self.surgery:
            return
        surg = host.db.get_value(
            "Surgery",
            self.surgery,
            ["patient", "patient_name", "operation_theatre", "primary_surgeon", "surgery_date", "primary_procedure", "postoperative_diagnosis", "anesthesia_type"],
            as_dict=True,
        )
        if surg:
            fill_blank(
                self,
                {
                    "patient": surg.patient,
                    "patient_name": surg.patient_name,
                    "operation_theatre": surg.operation_theatre,
                    "surgeon": surg.primary_surgeon,
                    "surgery_date": surg.surgery_date,
                    "surgery_name": surg.primary_procedure,
                    "postoperative_diagnosis": surg.postoperative_diagnosis,
                    "anesthesia_type": surg.anesthesia_type,
                },
            )

    def validate_recovery_times(self):
        if self.recovery_start_time and self.recovery_end_time:
            if get_datetime(self.recovery_end_time) <= get_datetime(self.recovery_start_time):
                host.throw(_("Recovery end time must be after recovery start time."))

    def calculate_aldrete_and_pain(self):
        """Aldrete: 5 items x 0-2 (max 10, ready at 9+). Extended with the pain item: max 12, ready at 11+."""
        items = ["aldrete_activity", "aldrete_respiration", "aldrete_circulation", "aldrete_consciousness", "aldrete_o2_saturation"]
        extended = cint(self.use_extended_aldrete)
        if extended:
            items.append("aldrete_pain")
        self.aldrete_score = sum(cint(self.get(i)) for i in items)
        self.pacu_discharge_ready = 1 if self.aldrete_score >= (11 if extended else 9) else 0

        vas = flt(self.vas_pain_score)
        self.pain_severity = "Severe" if vas >= 7 else "Moderate" if vas >= 4 else "Mild" if vas > 0 else "None"

    def assess_complications(self):
        found = []
        spo2, sbp, hr, temp = (flt(self.get(f)) for f in ("current_spo2", "current_systolic_bp", "current_heart_rate", "current_temperature"))
        if spo2 and spo2 < SPO2_LOW:
            found.append(_("Hypoxia (SpO2 {0}%)").format(spo2))
        if sbp and sbp < SBP_LOW:
            found.append(_("Hypotension (SBP {0})").format(sbp))
        elif sbp and sbp > SBP_HIGH:
            found.append(_("Hypertension (SBP {0})").format(sbp))
        if hr and hr > HR_HIGH:
            found.append(_("Tachycardia ({0} bpm)").format(hr))
        elif hr and hr < HR_LOW:
            found.append(_("Bradycardia ({0} bpm)").format(hr))
        if temp and temp > TEMP_HIGH:
            found.append(_("Pyrexia ({0} C)").format(temp))
        elif temp and temp < TEMP_LOW:
            found.append(_("Hypothermia ({0} C)").format(temp))
        for field, label in (
            ("nausea_vomiting", _("PONV")),
            ("wound_complication", _("Wound complication")),
            ("respiratory_complication", _("Respiratory complication")),
            ("bleeding_complication", _("Post-op bleeding")),
            ("urinary_retention", _("Urinary retention")),
        ):
            if cint(self.get(field)):
                found.append(label)
        self.has_complications = 1 if found else 0
        self.complication_summary = "; ".join(found)
        if found:
            host.msgprint(_("Post-op flags: {0}").format(", ".join(found)), alert=True, indicator="red")

    def determine_transfer_readiness(self):
        blockers = []
        if not cint(self.pacu_discharge_ready):
            blockers.append(_("Aldrete score {0} below threshold").format(self.aldrete_score))
        if flt(self.vas_pain_score) > 6:
            blockers.append(_("Uncontrolled pain (VAS {0})").format(self.vas_pain_score))
        if cint(self.has_complications):
            blockers.append(_("Active flags: {0}").format(self.complication_summary))
        if not cint(self.npo_status_ok):
            blockers.append(_("NPO status not cleared"))
        self.ward_transfer_blockers = "; ".join(blockers)
        if not blockers and not self.ward_transfer_status:
            self.ward_transfer_status = "Ready for Ward"
        elif blockers and self.ward_transfer_status in (None, "", "Ready for Ward"):
            self.ward_transfer_status = "Awaiting Review"

    def set_recovery_status(self):
        self.recovery_status = "Completed" if self.docstatus == 1 else (self.recovery_status or "In Recovery")

    def on_submit(self):
        self.db_set("recovery_status", "Completed")
        if cint(self.has_complications):
            notify_practitioner(
                self.surgeon,
                _("Post-op flags: {0}").format(self.patient_name),
                _("<p>Post-operative flags for <b>{0}</b>: {1}</p><ul><li>Aldrete: {2}</li><li>VAS: {3}/10</li><li>SpO2: {4}%</li><li>BP: {5}/{6}</li></ul><p>Note: {7}</p>").format(
                    self.patient_name, self.complication_summary, self.aldrete_score, self.vas_pain_score or "-",
                    self.current_spo2 or "-", self.current_systolic_bp or "-", self.current_diastolic_bp or "-", self.name,
                ),
            )


@host.whitelist()
def get_pacu_vitals_trend(surgery):
    """PACU monitoring rows for every post-operative note of a surgery."""
    host.has_permission("Post Operative Note", "read", throw=True)
    notes = host.get_all("Post Operative Note", filters={"surgery": surgery, "docstatus": ["!=", 2]}, pluck="name")
    rows = host.get_all("PACU Monitoring", filters={"parenttype": "Post Operative Note", "parent": ["in", notes or [""]]},
                        fields=["recorded_time", "heart_rate", "systolic_bp", "diastolic_bp", "spo2", "respiratory_rate", "temperature", "pain_score", "consciousness_level"])
    return sorted(rows, key=lambda r: str(r.recorded_time or ""))
