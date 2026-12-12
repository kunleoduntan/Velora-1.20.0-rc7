# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Critical Care Record: one signed ICU flowsheet entry for a shift: vital signs, organ support, fluid balance and the scoring that follows from them.

It calculates what should not be done by hand (MAP, fluid balance, PaO2/FiO2, tidal volume per kg, driving pressure, SOFA) and raises alerts. It never refuses to save a
sick patient's numbers. Signing (submitting) it is the recording practitioner's act and locks it."""


from carematrix import host, policy
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import cint, flt, getdate, nowdate

from carematrix.utils import scores
from carematrix.utils.clinical import at, current_practitioner, fill_patient_info, minutes_between, require_valid_licence

VENT_OXYGEN = ("Nasal Cannula", "Face Mask")
VENT_SUPPORT = ("Non-Invasive Ventilation", "Mechanical Ventilation - AC", "Mechanical Ventilation - SIMV", "Mechanical Ventilation - PSV", "HFOV", "ECMO")
MECHANICAL = tuple(m for m in VENT_SUPPORT if m.startswith("Mechanical") or m in ("HFOV", "ECMO"))


class CriticalCareRecord(Document):
    def validate(self):
        fill_patient_info(self)
        self.check_admission()
        self.read_vitals()
        self.fluid_balance_totals()
        self.ventilation()
        self.organ_scoring()
        self.raise_alerts()

    def check_admission(self):
        adm = host.db.get_value("Patient Admission", self.admission, ["patient", "admission_date", "admission_time", "primary_diagnosis"], as_dict=True)
        if not adm:
            return
        if adm.patient != self.patient:
            host.throw(_("The admission belongs to a different patient."))
        self.icu_admission_datetime = at(adm.admission_date, adm.admission_time)
        self.primary_diagnosis = self.primary_diagnosis or adm.primary_diagnosis
        if self.icu_admission_datetime and self.record_date:
            when = at(self.record_date, self.record_time)
            hours = minutes_between(self.icu_admission_datetime, self.icu_discharge_datetime or when, 2)
            if hours is not None:
                self.icu_los_hours = round(hours / 60, 1)
                self.icu_los_days = round(hours / 60 / 24, 1)

    def read_vitals(self):
        sbp, dbp = scores.parse_bp(self.blood_pressure)
        self.systolic_bp, self.diastolic_bp = sbp, dbp
        self.mean_arterial_pressure = scores.map_from_bp(sbp, dbp) or self.mean_arterial_pressure

    def fluid_balance_totals(self):
        self.total_intake = round(sum(flt(x) for x in (self.oral_intake, self.iv_fluids, self.blood_products)), 1)
        self.total_output = round(sum(flt(x) for x in (self.urine_output, self.drain_output, self.other_output)), 1)
        self.fluid_balance = round(self.total_intake - self.total_output, 1)

    def ventilation(self):
        mode = self.ventilation_mode
        self.ventilator_mode = mode
        self.on_supplemental_oxygen = 1 if mode in VENT_OXYGEN else 0
        self.on_mechanical_ventilation = 1 if mode in MECHANICAL else 0
        self.on_vasopressors = 1 if (self.vasopressors or "").strip() and host.strip_html(self.vasopressors).strip() else 0
        if flt(self.plateau_pressure) and self.peep is not None:
            self.driving_pressure = round(flt(self.plateau_pressure) - flt(self.peep), 1)
        else:
            self.driving_pressure = None
        patient = host.db.get_value("Healthcare Patient", self.patient, ["height", "gender"], as_dict=True)
        self.ideal_body_weight = scores.ideal_body_weight(patient.height, patient.gender == "Female") if patient else None
        self.tidal_volume_per_kg = round(flt(self.tidal_volume) / self.ideal_body_weight, 1) if (self.ideal_body_weight and flt(self.tidal_volume)) else None
        fio2 = flt(self.fio2)
        self.pao2_fio2_ratio = round(flt(self.pao2) / (fio2 / 100), 0) if (flt(self.pao2) and fio2) else None

    def organ_scoring(self):
        si = (self.lab_units or "SI (umol/L)").startswith("SI")
        total, parts, _missing = scores.sofa(
            pao2_fio2=self.pao2_fio2_ratio, resp_support=mode_supported(self.ventilation_mode), platelets=self.platelets, bilirubin_mgdl=scores.bilirubin_mgdl(self.bilirubin, si) if self.bilirubin not in (None, "") else None,
            map_=self.mean_arterial_pressure, on_vasopressors=cint(self.on_vasopressors), high_dose_vasopressors=cint(self.high_dose_vasopressors), gcs=self.gcs_score,
            creatinine_mgdl=scores.creatinine_mgdl(self.creatinine, si) if self.creatinine not in (None, "") else None, urine_ml_24h=self.urine_output_24h)
        self.sofa_score = total
        self.organ_failure_count = sum(1 for v in parts.values() if v >= 3)
        self.dysfunctional_organs = ", ".join(k for k, v in parts.items() if v >= 2) or None
        self.sofa_interpretation = f"SOFA {total}: " + ("; ".join(f"{k} {v}" for k, v in parts.items()) or "no data")
        self.sofa_mortality_risk = scores.sofa_interpretation(total) if parts else None

    def alerts(self):
        out = []
        if self.current_condition == "Deteriorating":
            out.append(_("Marked as deteriorating"))
        if self.mean_arterial_pressure and self.mean_arterial_pressure < 65:
            out.append(_("MAP {0}").format(self.mean_arterial_pressure))
        if flt(self.lactate) >= 4:
            out.append(_("Lactate {0}").format(self.lactate))
        if self.spo2 and cint(self.spo2) < 90:
            out.append(_("SpO2 {0}%").format(self.spo2))
        if self.tidal_volume_per_kg and self.tidal_volume_per_kg > 8:
            out.append(_("Tidal volume {0} mL/kg (lung-protective target 6-8)").format(self.tidal_volume_per_kg))
        if self.driving_pressure and self.driving_pressure > 15:
            out.append(_("Driving pressure {0} cmH2O (above 15)").format(self.driving_pressure))
        return out

    def raise_alerts(self):
        found = self.alerts()
        if found:
            host.msgprint("<br>".join(found), title=_("Critical care alert"), indicator="red", alert=True)

    # ---- signing -----------------------------------------------------------------------------------------------
    def before_submit(self):
        me = current_practitioner()
        if me != self.recorded_by and not policy.is_system_manager():
            host.throw(_("Only {0}, who made this record, can sign it.").format(self.recorded_by))
        require_valid_licence(self.recorded_by)

    def on_submit(self):
        if self.alerts() and self.attending_intensivist:
            user = host.db.get_value("Healthcare Practitioner", self.attending_intensivist, "user")
            if user:
                host.assign_task(user, self.doctype, self.name, _("ICU record {0} has alerts: please review.").format(self.name), "High")


def mode_supported(mode):
    return mode in VENT_SUPPORT


@host.whitelist()
def get_icu_census():
    """The ICU at a glance: the latest entry for each admission in the last two days."""
    host.has_permission("Critical Care Record", "read", throw=True)
    cutoff = host.add_days(nowdate(), -2)
    rows = host.get_list("Critical Care Record", filters={"record_date": [">=", cutoff], "docstatus": ["!=", 2]},
        fields=["name", "admission", "patient_name", "bed", "current_condition", "sofa_score", "mean_arterial_pressure", "on_mechanical_ventilation", "on_vasopressors", "record_date", "record_time"],
        order_by="record_date desc, record_time desc")
    latest = {}
    for r in rows:
        latest.setdefault(r.admission, r)
    return sorted(latest.values(), key=lambda r: (r.current_condition != "Deteriorating", -(r.sofa_score or 0)))
