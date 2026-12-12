# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Inpatient Record: the running chart of one admission (bedside vitals, intake/output, notes, safety flags).

Created automatically when an admission is submitted, closed automatically when the patient is discharged.
Detailed vitals can also be captured in Patient Vital Signs Log; the table here is for quick bedside observations.
"""
from carematrix import host
from carematrix.host import _
import json


from carematrix.base import CareDocument as Document
from carematrix.host import cint, flt, get_datetime, now_datetime, time_diff_in_seconds

from carematrix.utils.clinical import practitioner_name

# Decision-support thresholds, not diagnoses. Hospital clinical governance should review them.
TEMP_HIGH, TEMP_LOW = 38.5, 35.0
PULSE_HIGH, PULSE_LOW = 120, 50
SBP_HIGH, SBP_LOW = 180, 80
SPO2_LOW = 94
RR_HIGH, RR_LOW = 30, 10
GCS_LOW = 13
CLOSED_ADMISSION = {"Discharged": "Closed", "Died": "Closed", "Absconded": "Closed", "Cancelled": "Closed", "Transferred": "Transferred"}
VITAL_KEYS = ("recorded_datetime", "temperature", "pulse_rate", "systolic_bp", "diastolic_bp", "spo2", "respiratory_rate", "gcs_score")


class InpatientRecord(Document):
    def validate(self):
        self.fetch_admission_info()
        self.calculate_length_of_stay()
        self.assess_latest_vitals()
        self.calculate_fluid_balance()

    def fetch_admission_info(self):
        adm = host.db.get_value(
            "Patient Admission",
            self.admission,
            [
                "patient", "patient_name", "patient_age", "patient_gender", "ward", "ward_name", "bed", "admission_datetime",
                "discharge_datetime", "attending_physician", "primary_diagnosis", "acuity_level", "has_allergy",
                "isolation_required", "dnr_order", "admission_status",
            ],
            as_dict=True,
        )
        if not adm:
            return
        self.update({k: v for k, v in adm.items() if k != "admission_status"})
        self.attending_physician_name = practitioner_name(adm.attending_physician)
        self.status = CLOSED_ADMISSION.get(adm.admission_status, "Active")

    def calculate_length_of_stay(self):
        if not self.admission_datetime:
            return
        end = get_datetime(self.discharge_datetime) if self.discharge_datetime else now_datetime()
        minutes = max(0, time_diff_in_seconds(end, get_datetime(self.admission_datetime)) / 60)
        self.current_los_hours = round(minutes / 60, 1)
        days, rem = divmod(int(minutes // 60), 24)
        self.current_los_display = f"{days}d {rem}h" if days and rem else f"{days}d" if days else f"{rem}h"

    def latest_vitals(self):
        rows = [r for r in self.vital_signs or [] if r.recorded_datetime]
        return max(rows, key=lambda r: get_datetime(r.recorded_datetime)) if rows else None

    def assess_latest_vitals(self):
        latest = self.latest_vitals()
        alerts = []
        if latest:
            t, p, sbp, dbp = flt(latest.temperature), flt(latest.pulse_rate), flt(latest.systolic_bp), flt(latest.diastolic_bp)
            spo2, rr, gcs = flt(latest.spo2), flt(latest.respiratory_rate), flt(latest.gcs_score)
            if t and t > TEMP_HIGH:
                alerts.append(_("Temp {0} C (fever)").format(t))
            elif t and t < TEMP_LOW:
                alerts.append(_("Temp {0} C (hypothermia)").format(t))
            if p and p > PULSE_HIGH:
                alerts.append(_("Pulse {0} (tachycardia)").format(p))
            elif p and p < PULSE_LOW:
                alerts.append(_("Pulse {0} (bradycardia)").format(p))
            if sbp and sbp > SBP_HIGH:
                alerts.append(_("BP {0}/{1} (severe hypertension)").format(sbp, dbp or "?"))
            elif sbp and sbp < SBP_LOW:
                alerts.append(_("BP {0}/{1} (hypotension)").format(sbp, dbp or "?"))
            if spo2 and spo2 < SPO2_LOW:
                alerts.append(_("SpO2 {0}% (low)").format(spo2))
            if rr and rr > RR_HIGH:
                alerts.append(_("RR {0} (tachypnoea)").format(rr))
            elif rr and rr < RR_LOW:
                alerts.append(_("RR {0} (bradypnoea)").format(rr))
            if gcs and gcs < GCS_LOW:
                alerts.append(_("GCS {0} (reduced consciousness)").format(gcs))
        self.vital_alerts = "; ".join(alerts)
        self.has_vital_alerts = 1 if alerts else 0
        if alerts:
            host.msgprint(_("Vital sign alerts: {0}").format(self.vital_alerts), alert=True, indicator="red")

    def calculate_fluid_balance(self):
        rows = self.fluid_balance or []
        self.total_intake_ml = sum(flt(r.volume_ml) for r in rows if r.entry_type == "Intake")
        self.total_output_ml = sum(flt(r.volume_ml) for r in rows if r.entry_type == "Output")
        self.fluid_balance_ml = round(self.total_intake_ml - self.total_output_ml, 1)


def create_for_admission(admission):
    """Create the chart for a submitted admission (idempotent); returns its name."""
    existing = host.db.get_value("Inpatient Record", {"admission": admission}, "name")
    if existing:
        return existing
    doc = host.new_doc("Inpatient Record")
    doc.admission = admission
    doc.insert(ignore_permissions=True)
    return doc.name


def close_for_admission(admission, discharge_datetime=None, status="Closed"):
    name = host.db.get_value("Inpatient Record", {"admission": admission}, "name")
    if name:
        host.db.set_value("Inpatient Record", name, {"status": status, "discharge_datetime": discharge_datetime})


@host.whitelist()
def get_inpatient_record_summary(admission):
    name = host.db.get_value("Inpatient Record", {"admission": admission}, "name")
    if not name:
        return None
    host.has_permission("Inpatient Record", "read", name, throw=True)
    return host.db.get_value(
        "Inpatient Record", name,
        ["name", "status", "current_los_display", "vital_alerts", "has_vital_alerts", "fluid_balance_ml", "total_intake_ml", "total_output_ml", "acuity_level"],
        as_dict=True,
    )


@host.whitelist()
def add_vital_signs(inpatient_record, vitals_data):
    """Append one bedside observation. Only known vital fields are accepted."""
    doc = host.get_doc("Inpatient Record", inpatient_record)
    doc.check_permission("write")
    if doc.status != "Active":
        host.throw(_("This inpatient record is {0}; vitals can no longer be added.").format(doc.status))
    data = json.loads(vitals_data) if isinstance(vitals_data, str) else dict(vitals_data)
    entry = {k: data.get(k) for k in VITAL_KEYS if data.get(k) not in (None, "")}
    entry["recorded_datetime"] = entry.get("recorded_datetime") or now_datetime()
    entry["recorded_by"] = host.session.user
    doc.append("vital_signs", entry)
    doc.save()
    return {"name": doc.name, "vital_alerts": doc.vital_alerts}
