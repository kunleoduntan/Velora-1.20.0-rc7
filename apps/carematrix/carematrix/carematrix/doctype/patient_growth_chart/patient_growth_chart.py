# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Patient Growth Chart: a child's measurements, with z-scores and percentiles from the WHO growth standards.

CareMatrix ships NO growth reference numbers. The hospital loads the official WHO tables into Growth Reference (Data Import). A z-score is calculated (LMS method) only from
that table, for the child's sex and age; where it has no row the measurement is simply "not assessed". Once signed (submitted), a measurement cannot be altered."""


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import cint, flt, getdate, nowdate

from carematrix.utils import growth
from carematrix.utils.clinical import age_string, bmi as calc_bmi

LIMITS = {"weight": (0.3, 250, "kg"), "height": (15, 250, "cm"), "head_circumference": (15, 70, "cm")}
INDICATOR_FIELDS = (("Weight-for-age", "weight", "weight_z_score", "weight_percentile"), ("Length/Height-for-age", "height", "height_z_score", "height_percentile"),
    ("BMI-for-age", "bmi", "bmi_z_score", "bmi_percentile"), ("Head circumference-for-age", "head_circumference", "head_circumference_z_score", "head_circumference_percentile"))


class PatientGrowthChart(Document):
    def validate(self):
        self.fetch_patient()
        self.validate_measurements()
        self.bmi = calc_bmi(self.weight, self.height)
        self.work_out_age()
        self.assess()

    def fetch_patient(self):
        p = host.db.get_value("Healthcare Patient", self.patient, ["patient_name", "date_of_birth", "gender"], as_dict=True)
        if not p or not p.date_of_birth:
            host.throw(_("The patient needs a date of birth before growth can be assessed."))
        self.patient_name, self.date_of_birth, self.gender, self.patient_age = p.patient_name, p.date_of_birth, p.gender, age_string(p.date_of_birth)

    def validate_measurements(self):
        if self.measurement_date and getdate(self.measurement_date) > getdate(nowdate()):
            host.throw(_("The measurement date cannot be in the future."))
        if self.measurement_date and getdate(self.measurement_date) < getdate(self.date_of_birth):
            host.throw(_("The measurement cannot be before the child was born."))
        for field, (lo, hi, unit) in LIMITS.items():
            value = self.get(field)
            if value not in (None, "", 0) and not lo <= flt(value) <= hi:
                host.throw(_("{0} {1} {2} is not plausible ({3} to {4} {2}). Please re-measure or correct it.").format(host.label(self.doctype, field), value, unit, lo, hi))

    def work_out_age(self):
        dob, on = getdate(self.date_of_birth), getdate(self.measurement_date)
        self.age_at_measurement_days = (on - dob).days
        self.age_at_measurement_months = growth.age_in_months(dob, on)
        self.age_at_measurement_years = int(self.age_at_measurement_months // 12)
        self.age_at_measurement = f"{self.age_at_measurement_years}y {int(self.age_at_measurement_months % 12)}m"
        if self.age_at_measurement_years >= 19:
            host.msgprint(_("Growth charts are for patients under 19."), alert=True, indicator="orange")

    def reference(self, indicator):
        rows = host.get_all("Growth Reference", filters={"indicator": indicator, "sex": self.gender}, fields=["age_months", "l_value", "m_value", "s_value"])
        return [(r.age_months, r.l_value, r.m_value, r.s_value) for r in rows]

    def assess(self):
        """Z-scores and classifications from the loaded reference; whatever it cannot cover is reported as not assessed."""
        notes, z = [], {}
        if self.gender not in ("Male", "Female"):
            notes.append(_("Sex is not recorded as male or female, so no reference applies."))
        for indicator, field, z_field, pct_field in INDICATOR_FIELDS:
            value = self.get(field)
            self.set(z_field, None); self.set(pct_field, None)
            if value in (None, "", 0) or self.gender not in ("Male", "Female"):
                continue
            lms = growth.interpolate(self.reference(indicator), self.age_at_measurement_months)
            if not lms:
                notes.append(_("{0}: no reference row for this age and sex (load the WHO table into Growth Reference).").format(indicator))
                continue
            z[field] = growth.lms_z(value, *lms)
            self.set(z_field, z[field]); self.set(pct_field, growth.percentile(z[field]))
        self.weight_status, self.height_status = growth.weight_class(z.get("weight")), growth.height_class(z.get("height"))
        self.bmi_status, self.head_status = growth.bmi_class(z.get("bmi"), self.age_at_measurement_months), growth.head_class(z.get("head_circumference"))
        self.reference_note = "; ".join(notes) or None
        prev = self.previous_measurement()
        self.growth_velocity_status = growth.velocity_status(prev.weight_z_score if prev else None, z.get("weight"), prev.weight if prev else None, flt(self.weight) or None,
            (getdate(self.measurement_date) - getdate(prev.measurement_date)).days if prev else None) or None
        flags = [f for f in (self.weight_status, self.height_status, self.bmi_status, self.head_status) if f and not f.startswith("Normal")]
        if self.growth_velocity_status == "Decreased":
            flags.append("Growth faltering: weight fell against the last measurement")
        self.growth_flags = "; ".join(flags) or None
        self.growth_status = ("Below Expected" if any(v is not None and v < -2 for v in (z.get("weight"), z.get("height"))) else "Above Expected" if any(v is not None and v > 2 for v in (z.get("weight"), z.get("height")))
            else "Appropriate for Age" if z else None)
        self.growth_pattern = ("Obese" if self.bmi_status == "Obese" else "Overweight" if self.bmi_status == "Overweight" else "Underweight" if self.weight_status in ("Underweight", "Severely Underweight") or "Wasting" in (self.bmi_status or "") or "Thinness" in (self.bmi_status or "")
            else "Stunted" if self.height_status in ("Stunted", "Severely Stunted") else "Normal" if z else None)
        if flags:
            host.msgprint(_("Growth flags: {0}").format("; ".join(flags)), alert=True, indicator="orange")

    def previous_measurement(self):
        rows = host.get_all("Patient Growth Chart", filters={"patient": self.patient, "docstatus": 1, "measurement_date": ["<", self.measurement_date], "name": ["!=", self.name or ""]},
            fields=["weight", "weight_z_score", "measurement_date"], order_by="measurement_date desc", limit_page_length=1)
        return rows[0] if rows else None

    def on_submit(self):
        """The newest signed measurement becomes the patient's current weight and height (used for doses and BMI)."""
        latest = host.db.get_value("Healthcare Patient", self.patient, "last_growth_measurement_date")
        if not latest or getdate(self.measurement_date) >= getdate(latest):
            host.db.set_value("Healthcare Patient", self.patient, {"last_growth_measurement_date": self.measurement_date, "weight": self.weight, "height": self.height})


@host.whitelist()
def get_growth_history(patient, limit=20):
    host.has_permission("Patient Growth Chart", "read", throw=True)
    return host.get_list("Patient Growth Chart", filters={"patient": patient, "docstatus": 1},
        fields=["name", "measurement_date", "weight", "height", "head_circumference", "bmi", "age_at_measurement as age_at_measurement_string", "age_at_measurement_months", "weight_percentile as weight_for_age_percentile",
            "height_percentile as height_for_age_percentile", "weight_status", "height_status"], order_by="measurement_date asc", limit_page_length=min(cint(limit) or 20, 100))
