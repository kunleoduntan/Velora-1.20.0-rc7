# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Medication Administration Record: one scheduled dose, from "due" to "given / refused / omitted".

Safety rules enforced here:
  * the recorded allergies of the patient are checked against the drug (name, generic, brand, ingredients, class)
  * the identity / drug / dose / allergy checks must be ticked before a dose can be recorded as given
  * a controlled drug needs a second person as witness
  * a dose is either given, refused or omitted, never several at once
"""


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import add_to_date, cint, flt, get_datetime, getdate, now_datetime, strip_html, today

from carematrix.utils.clinical import age_string, practitioner_name

LATE_AFTER_MINUTES = 60
FREQUENCY_HOURS = {
    "once daily": 24, "twice daily": 12, "three times daily": 8, "four times daily": 6, "every 2 hours": 2, "every 4 hours": 4,
    "every 6 hours": 6, "every 8 hours": 8, "every 12 hours": 12, "od": 24, "bd": 12, "tds": 8, "qds": 6,
}


def frequency_hours(text):
    """Hours between doses from free text such as 'Every 6 Hours', 'q8h', 'BD'. None if unknown."""
    t = (text or "").strip().lower()
    if t in FREQUENCY_HOURS:
        return FREQUENCY_HOURS[t]
    import re

    m = re.fullmatch(r"q\s*(\d+)\s*h", t) or re.fullmatch(r"every\s+(\d+)\s+hours?", t)
    return int(m.group(1)) if m else None


def medication_terms(med):
    """Lower-case names a medication may be known by (used for the allergy check)."""
    terms = {med.get("medication_name"), med.get("generic_name"), med.get("therapeutic_class"), med.get("pharmacological_class")}
    terms |= {x.strip() for x in (med.get("brand_names") or "").replace(";", ",").split(",")}
    terms |= {x.strip() for x in strip_html(med.get("active_ingredients") or "").replace(";", ",").replace("\n", ",").split(",")}
    return {t.lower() for t in terms if t and len(t.strip()) >= 3}


def allergy_matches(allergens, terms):
    """Allergens (active ones) that match any term, by containment either way. Deliberately over-cautious."""
    hits = []
    for allergen in allergens:
        a = (allergen or "").strip().lower()
        if len(a) >= 3 and any(a in t or t in a for t in terms):
            hits.append(allergen)
    return hits


ORDER_OK = ("Verified", "Dispensed", "Administered")


class MedicationAdministrationRecord(Document):
    def validate(self):
        self.fetch_patient_and_medication_info()
        self.validate_outcome_consistency()
        self.check_allergies()
        self.validate_administration_requirements()
        self.calculate_variance()
        self.set_status()
        self.calculate_next_dose()

    # ---- data ------------------------------------------------------------------------------
    def fetch_patient_and_medication_info(self):
        p = host.db.get_value("Healthcare Patient", self.patient, ["patient_name", "date_of_birth", "weight"], as_dict=True)
        if p:
            self.patient_name, self.patient_age, self.patient_weight = p.patient_name, age_string(p.date_of_birth), p.weight
        if self.medication:
            m = host.db.get_value("Healthcare Medication", self.medication, ["medication_name", "therapeutic_class", "controlled_substance"], as_dict=True)
            if m:
                self.medication_name, self.drug_class, self.is_controlled_substance = m.medication_name, m.therapeutic_class, cint(m.controlled_substance)
        self.administered_by_name = practitioner_name(self.administered_by)
        if self.admission and not self.inpatient_record:
            self.inpatient_record = host.db.get_value("Inpatient Record", {"admission": self.admission}, "name")

    def scheduled_dt(self):
        return get_datetime(f"{self.record_date} {self.scheduled_time}") if self.record_date and self.scheduled_time else None

    # ---- safety rules -------------------------------------------------------------------------
    def validate_outcome_consistency(self):
        chosen = [n for n, on in (("given", self.administered), ("refused", self.medication_refused), ("omitted", self.medication_omitted)) if cint(on)]
        if len(chosen) > 1:
            host.throw(_("A dose can only be one of given, refused or omitted (found: {0}).").format(", ".join(chosen)))
        if cint(self.medication_refused) and not strip_html(self.refusal_reason or "").strip():
            host.throw(_("Record why the patient refused the medication."))
        if cint(self.medication_omitted) and not self.omission_reason:
            host.throw(_("Record why the dose was omitted."))

    def check_allergies(self):
        if not (self.patient and self.medication):
            return
        allergens = host.get_all(
            "Patient Allergy Item", filters={"parent": self.patient, "parenttype": "Healthcare Patient", "status": "Active"}, pluck="allergen"
        )
        if not allergens:
            return
        med = host.db.get_value(
            "Healthcare Medication", self.medication,
            ["medication_name", "generic_name", "brand_names", "active_ingredients", "therapeutic_class", "pharmacological_class"], as_dict=True,
        )
        hits = allergy_matches(allergens, medication_terms(med or {}))
        if not hits:
            return
        message = _("ALLERGY ALERT: {0} has a recorded allergy ({1}) that matches {2}.").format(self.patient_name or self.patient, ", ".join(hits), self.medication_name or self.medication)
        if cint(self.administered):
            if not (strip_html(self.allergy_override_reason or "").strip() and self.allergy_override_by):
                host.throw(message + " " + _("Do not give. A supervising clinician must document an override first."))
            host.msgprint(message + " " + _("Override recorded."), alert=True, indicator="orange")
        else:
            host.msgprint(message, indicator="red")

    def validate_administration_requirements(self):
        if not cint(self.administered):
            return
        if self.medication_order:
            status = host.db.get_value("Medication Order", self.medication_order, "order_status")
            if status and status not in ORDER_OK:
                host.throw(_("Medication order {0} is {1}. A dose can only be given against a verified order.").format(self.medication_order, status))
        self.actual_administration_time = self.actual_administration_time or now_datetime()
        if not self.administered_by:
            host.throw(_("Record who administered the dose."))
        missing = [
            label
            for field, label in (
                ("patient_identification_verified", _("patient identity")), ("medication_verified", _("medication")),
                ("dose_verified", _("dose")), ("allergies_checked", _("allergies")),
            )
            if not cint(self.get(field))
        ]
        if missing:
            host.throw(_("Confirm {0} before recording the dose as given.").format(", ".join(missing)))
        if cint(self.is_controlled_substance):
            if not self.witnessed_by:
                host.throw(_("A controlled drug needs a witness."))
            if self.witnessed_by == self.administered_by:
                host.throw(_("The witness must be a different person from the administering nurse."))

    # ---- timing & status --------------------------------------------------------------------
    def calculate_variance(self):
        self.administration_variance = ""
        if self.scheduled_dt() and self.actual_administration_time:
            minutes = round((get_datetime(self.actual_administration_time) - self.scheduled_dt()).total_seconds() / 60)
            if abs(minutes) > LATE_AFTER_MINUTES:
                self.administration_variance = _("{0} min {1}").format(abs(minutes), _("late") if minutes > 0 else _("early"))
                host.msgprint(_("Dose given {0} the scheduled time.").format(self.administration_variance), alert=True, indicator="orange")

    def set_status(self):
        if cint(self.administered):
            self.status = "Administered"
        elif cint(self.medication_refused):
            self.status = "Refused"
        elif cint(self.medication_omitted):
            self.status = "Omitted"
        elif self.scheduled_dt() and (now_datetime() - self.scheduled_dt()).total_seconds() > LATE_AFTER_MINUTES * 60:
            self.status = "Delayed"
        else:
            self.status = "Scheduled"

    def calculate_next_dose(self):
        hours = frequency_hours(self.frequency)
        self.next_dose_time = add_to_date(self.actual_administration_time, hours=hours) if (cint(self.administered) and hours) else None

    # ---- lifecycle -------------------------------------------------------------------------------
    def before_submit(self):
        if self.status == "Scheduled" or self.status == "Delayed":
            host.throw(_("Record the outcome (given, refused or omitted) before submitting."))

    def on_submit(self):
        if self.inpatient_record and cint(self.administered):
            host.db.set_value("Inpatient Record", self.inpatient_record, "last_medication", self.medication_name)


@host.whitelist()
def get_patient_mar(patient, date=None):
    host.has_permission("Medication Administration Record", "read", throw=True)
    filters = {"patient": patient}
    if date:
        filters["record_date"] = date
    return host.get_list(
        "Medication Administration Record",
        filters=filters,
        fields=["name", "medication_name", "prescribed_dose as dosage", "frequency", "route", "scheduled_time", "actual_administration_time", "status", "administered_by_name"],
        order_by="scheduled_time asc",
    )


@host.whitelist()
def mark_administered(mar_name, actual_time=None, administered_by=None, remarks="", patient_identification_verified=0, medication_verified=0, dose_verified=0, allergies_checked=0, witnessed_by=None):
    """Record a dose as given. The safety checks must be confirmed by the caller; they are validated like on the form."""
    doc = host.get_doc("Medication Administration Record", mar_name)
    doc.check_permission("write")
    if doc.docstatus != 0:
        host.throw(_("This dose has already been recorded."))
    doc.update(
        {
            "administered": 1,
            "actual_administration_time": actual_time or now_datetime(),
            "administered_by": administered_by or host.db.get_value("Healthcare Practitioner", {"user": host.session.user}, "name"),
            "administration_notes": remarks,
            "patient_identification_verified": cint(patient_identification_verified),
            "medication_verified": cint(medication_verified),
            "dose_verified": cint(dose_verified),
            "allergies_checked": cint(allergies_checked),
            "witnessed_by": witnessed_by or doc.witnessed_by,
        }
    )
    doc.save()
    return "success"


@host.whitelist()
def get_pending_medications(inpatient_record):
    host.has_permission("Medication Administration Record", "read", throw=True)
    return host.get_list(
        "Medication Administration Record",
        filters={"inpatient_record": inpatient_record, "status": ["in", ["Scheduled", "Delayed"]], "docstatus": 0},
        fields=["name", "medication_name", "prescribed_dose as dosage", "route", "scheduled_time", "frequency", "status"],
        order_by="scheduled_time asc",
    )
