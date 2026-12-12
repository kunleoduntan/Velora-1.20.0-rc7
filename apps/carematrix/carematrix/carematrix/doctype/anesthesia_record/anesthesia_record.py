# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import cint, flt, get_datetime

from carematrix.utils.clinical import bmi as calc_bmi
from carematrix.utils.clinical import (
    fill_blank,
    fmt_minutes,
    minutes_between,
    practitioner_name,
    roman,
)


class AnesthesiaRecord(Document):
    def validate(self):
        self.fetch_surgery_and_patient_info()
        self.anesthesiologist_name = practitioner_name(self.anesthesiologist)
        self.calculate_duration()
        self.calculate_drug_totals()
        self.calculate_fluid_balance()
        self.assess_asa()
        self.check_critical_events()

    def fetch_surgery_and_patient_info(self):
        if self.surgery:
            surg = host.db.get_value(
                "Surgery",
                self.surgery,
                ["patient", "patient_name", "operation_theatre", "primary_surgeon", "surgery_date", "anesthesia_type", "anesthesiologist"],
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
                        "anesthesia_type": surg.anesthesia_type,
                        "anesthesiologist": surg.anesthesiologist,
                    },
                )
        if self.patient:
            info = host.db.get_value("Healthcare Patient", self.patient, ["weight", "height", "blood_group"], as_dict=True)
            if info:
                fill_blank(self, {"patient_weight": info.weight, "patient_height": info.height, "patient_blood_group": info.blood_group})
        self.bmi = calc_bmi(self.patient_weight, self.patient_height)

    def calculate_duration(self):
        if self.anesthesia_start_time and self.anesthesia_end_time:
            if get_datetime(self.anesthesia_end_time) <= get_datetime(self.anesthesia_start_time):
                host.throw(_("Anesthesia end time must be after the start time."))
            self.total_anesthesia_minutes = minutes_between(self.anesthesia_start_time, self.anesthesia_end_time)
            self.anesthesia_duration_display = fmt_minutes(self.total_anesthesia_minutes)

    def calculate_drug_totals(self):
        drugs = self.drugs_administered or []
        self.total_drugs_administered = len(drugs)
        self.induction_agent_count = sum(1 for d in drugs if d.drug_category == "Induction Agent")
        self.opioid_count = sum(1 for d in drugs if d.drug_category == "Opioid")

    def calculate_fluid_balance(self):
        total_in = flt(self.crystalloids_given) + flt(self.colloids_given) + flt(self.blood_products_ml)
        total_out = flt(self.estimated_blood_loss) + flt(self.urine_output) + flt(self.other_output_ml)
        self.total_fluids_in = round(total_in, 1)
        self.total_fluid_output_ml = round(total_out, 1)
        self.fluid_balance_ml = round(total_in - total_out, 1)

    def assess_asa(self):
        """The score only ever goes up from the recorded conditions; an ASA class chosen by the anaesthetist is respected."""
        score = max(1, cint(self.asa_physical_status_score))
        chosen = (self.asa_classification or "").replace("ASA", "").strip()
        for n, r in {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V", 6: "VI"}.items():
            if chosen == r:
                score = max(score, n)
        if cint(self.has_active_life_threatening_condition):
            score = max(score, 4)
        elif cint(self.has_severe_systemic_disease):
            score = max(score, 3)
        elif cint(self.has_mild_systemic_disease):
            score = max(score, 2)
        self.asa_physical_status_score = score
        self.asa_classification = f"ASA {roman(score)}"

    def check_critical_events(self):
        critical = [e for e in self.anesthesia_events or [] if e.event_severity in ("Critical", "Major")]
        self.had_critical_events = 1 if critical else 0
        if critical:
            host.msgprint(_("{0} critical anesthesia event(s) recorded.").format(len(critical)), alert=True, indicator="red")

    def on_submit(self):
        if self.surgery and self.total_anesthesia_minutes:
            host.db.set_value("Surgery", self.surgery, "anesthesia_duration_minutes", self.total_anesthesia_minutes)


@host.whitelist()
def get_drug_library(anesthesia_type=None):
    host.has_permission("Anesthesia Record", "read", throw=True)
    return {
        "Induction Agents": ["Propofol", "Thiopentone", "Ketamine", "Etomidate"],
        "Volatile Agents": ["Sevoflurane", "Desflurane", "Isoflurane"],
        "Opioids": ["Fentanyl", "Morphine", "Remifentanil", "Sufentanil"],
        "Muscle Relaxants": ["Rocuronium", "Atracurium", "Suxamethonium", "Vecuronium"],
        "Reversal Agents": ["Neostigmine", "Sugammadex", "Atropine"],
        "Vasopressors": ["Ephedrine", "Phenylephrine", "Norepinephrine", "Adrenaline"],
        "Analgesics": ["Paracetamol", "Ketorolac", "Diclofenac", "Tramadol"],
        "Anti-emetics": ["Ondansetron", "Dexamethasone", "Metoclopramide"],
    }
