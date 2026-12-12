# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import cint, flt, getdate

from carematrix.utils.clinical import age_string, bmi as calc_bmi

# plausible human limits (values outside these are almost certainly a typing error)
LIMITS = {"temperature": (25, 45, "C"), "bp_systolic": (40, 300, "mmHg"), "pulse": (10, 300, "bpm"), "oxygen_saturation": (50, 100, "%")}


def to_celsius(value, unit):
    return round((flt(value) - 32) * 5 / 9, 1) if unit == "°F" else flt(value)


def to_kg(value, unit):
    return round(flt(value) * 0.45359237, 2) if unit == "lbs" else flt(value)


def to_cm(value, unit):
    return round(flt(value) * 2.54, 1) if unit == "inches" else flt(value)


class PatientVitalSignsLog(Document):
    def validate(self):
        self.fetch_patient_info()
        self.set_recorder()
        self.calculate_derived_values()
        self.assess_vital_status()
        self.validate_plausible_values()

    # ---- helpers -----------------------------------------------------------------------
    @property
    def temp_c(self):
        return to_celsius(self.temperature, self.temperature_unit)

    @property
    def weight_kg(self):
        return to_kg(self.weight, self.weight_unit)

    @property
    def height_cm(self):
        return to_cm(self.height, self.height_unit)

    @property
    def hr(self):
        return flt(self.heart_rate) or flt(self.pulse)

    # ---- data ----------------------------------------------------------------------------
    def fetch_patient_info(self):
        info = host.db.get_value("Healthcare Patient", self.patient, ["patient_name", "date_of_birth"], as_dict=True)
        if info:
            self.patient_name = info.patient_name
            self.patient_age = age_string(info.date_of_birth)

    def set_recorder(self):
        """recorded_by links to a practitioner, so use the logged-in user's practitioner record (if they have one)."""
        if self.is_new() and not self.recorded_by:
            self.recorded_by = host.db.get_value("Healthcare Practitioner", {"user": host.session.user}, "name")

    def calculate_derived_values(self):
        if self.bp_systolic and self.bp_diastolic:
            self.mean_arterial_pressure = round((flt(self.bp_diastolic) * 2 + flt(self.bp_systolic)) / 3, 1)
            self.pulse_pressure = flt(self.bp_systolic) - flt(self.bp_diastolic)
        if self.weight and self.height:
            self.bmi = calc_bmi(self.weight_kg, self.height_cm)

    def assess_vital_status(self):
        """Banded interpretation of each reading (always on normalised units: C, kg, cm)."""
        if self.bp_systolic:
            s = flt(self.bp_systolic)
            self.bp_status = (
                "Hypertensive Crisis" if s >= 180 else "Stage 2 Hypertension" if s >= 140 else "Stage 1 Hypertension" if s >= 130
                else "Elevated" if s >= 120 else "Normal" if s >= 90 else "Hypotension"
            )
        if self.hr:
            h = self.hr
            self.hr_status = (
                "Critical Tachycardia" if h > 150 else "Tachycardia" if h > 100 else "Normal" if h >= 60
                else "Bradycardia" if h >= 40 else "Critical Bradycardia"
            )
        if self.temperature:
            t = self.temp_c
            self.temp_status = (
                "Hyperpyrexia" if t >= 41 else "High Fever" if t >= 38.5 else "Fever" if t >= 37.5 else "Normal" if t >= 36
                else "Mild Hypothermia" if t >= 35 else "Hypothermia"
            )
        if self.oxygen_saturation:
            o = flt(self.oxygen_saturation)
            self.spo2_status = "Normal" if o >= 95 else "Low" if o >= 90 else "Critical"
        if self.blood_glucose:
            g = flt(self.blood_glucose)
            self.glucose_status = "Hypoglycemia" if g < 3.9 else "Normal" if g <= 7.8 else "Pre-diabetic Range" if g <= 11.1 else "Hyperglycemia"

    def validate_plausible_values(self):
        readings = {"temperature": self.temp_c if self.temperature else 0, "bp_systolic": self.bp_systolic, "pulse": self.hr, "oxygen_saturation": self.oxygen_saturation}
        bad = [
            _("{0} {1} {2} is outside {3} to {4}").format(host.label(self.doctype, f), v, unit, lo, hi)
            for f, (lo, hi, unit) in LIMITS.items()
            if (v := flt(readings.get(f))) and not lo <= v <= hi
        ]
        if not bad:
            return
        message = "<br>".join(bad)
        if self.docstatus == 1 or self.flags.in_submit:
            host.throw(_("Please correct these implausible values before submitting:<br>{0}").format(message))
        host.msgprint(_("Please verify:<br>{0}").format(message), indicator="orange")

    # ---- lifecycle ---------------------------------------------------------------------------
    def before_submit(self):
        self.flags.in_submit = True
        self.validate_plausible_values()

    def on_submit(self):
        self.alert_if_critical()
        self.update_patient_latest_vitals()

    def alert_if_critical(self):
        alerts = []
        if flt(self.bp_systolic) >= 180:
            alerts.append(_("Hypertensive crisis (SBP {0})").format(self.bp_systolic))
        if self.bp_systolic and flt(self.bp_systolic) < 90:
            alerts.append(_("Hypotension (SBP {0})").format(self.bp_systolic))
        if self.oxygen_saturation and flt(self.oxygen_saturation) < 90:
            alerts.append(_("Critical SpO2 ({0}%)").format(self.oxygen_saturation))
        if self.temperature and (self.temp_c >= 40 or self.temp_c < 35):
            alerts.append(_("Abnormal temperature ({0} C)").format(self.temp_c))
        if self.blood_glucose and flt(self.blood_glucose) < 3.9:
            alerts.append(_("Hypoglycemia ({0} mmol/L)").format(self.blood_glucose))
        if alerts:
            # scoped to users who can read this document, so patient data is not broadcast to everyone
            host.publish_realtime(
                "carematrix_vital_alert",
                {"patient": self.patient, "patient_name": self.patient_name, "alerts": alerts, "vital_log": self.name},
                doctype=self.doctype,
                docname=self.name,
            )

    def update_patient_latest_vitals(self):
        """Only move the patient's 'latest' vitals forward, never back (entries can be logged late)."""
        last = host.db.get_value("Healthcare Patient", self.patient, "last_vital_date")
        if last and getdate(last) > getdate(self.recording_date):
            return
        values = {"last_vital_date": self.recording_date}
        if self.bp_systolic:
            values["last_bp"] = f"{self.bp_systolic}/{self.bp_diastolic or '?'}"
        if self.weight:
            values["last_weight"] = self.weight_kg
        host.db.set_value("Healthcare Patient", self.patient, values)


@host.whitelist()
def get_vitals_history(patient, limit=20, from_date=None, to_date=None):
    host.has_permission("Patient Vital Signs Log", "read", throw=True)
    filters = [["patient", "=", patient], ["docstatus", "=", 1]]
    if from_date:
        filters.append(["recording_date", ">=", from_date])
    if to_date:
        filters.append(["recording_date", "<=", to_date])
    return host.get_list(
        "Patient Vital Signs Log",
        filters=filters,
        fields=[
            "name", "recording_date as log_date", "recording_time as log_time", "temperature", "temperature_unit", "pulse as pulse_rate",
            "bp_systolic as systolic_bp", "bp_diastolic as diastolic_bp", "respiratory_rate", "oxygen_saturation", "blood_glucose",
            "weight", "weight_unit", "height", "bmi", "mean_arterial_pressure", "bp_status", "hr_status", "spo2_status",
        ],
        order_by="recording_date desc, recording_time desc",
        limit_page_length=min(cint(limit) or 20, 200),
    )
