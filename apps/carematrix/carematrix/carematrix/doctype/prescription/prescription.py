# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Prescription: the prescriber's signed instruction to dispense.

  * A draft can be prepared by anyone; only the named prescriber (or a System Manager, for corrections) can SIGN it (submit).
  * A recorded allergy matching a drug blocks signing unless the prescriber documents an override.
  * Controlled drugs need a justification, no refills and the prescriber's registration number.
  * Dispensing is recorded by pharmacy staff; nobody else can mark a prescription dispensed.
"""


from carematrix import host, policy
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import add_days, cint, flt, getdate, now_datetime, nowdate, strip_html

from carematrix.carematrix.doctype.medication_administration_record.medication_administration_record import frequency_hours
from carematrix.utils.clinical import dose_problems, SERIOUS_INTERACTIONS, interaction_hits, age_string, allergy_hits, current_practitioner, practitioner_name, require_valid_licence

UNIT_DAYS = {"Days": 1, "Weeks": 7, "Months": 30}
CONTROLLED_TYPES = ("Controlled Substance", "Narcotic")


def duration_days(row):
    return cint(row.duration) * UNIT_DAYS.get(row.duration_unit or "Days", 1)


def estimated_quantity(row):
    """Dose-count for a course: doses per day x days. An estimate only (it ignores how many units make one dose)."""
    hours = frequency_hours(row.frequency)
    return round(24 / hours * duration_days(row), 1) if hours and duration_days(row) else 0


class Prescription(Document):
    def validate(self):
        self.fetch_patient_and_prescriber()
        self.validate_items()
        self.flag_controlled_drugs()
        self.set_validity()
        self.warn_about_allergies()
        self.check_interactions()
        self.derive_status()

    def fetch_patient_and_prescriber(self):
        p = host.db.get_value("Healthcare Patient", self.patient, ["patient_name", "date_of_birth", "gender", "weight"], as_dict=True)
        if p:
            self.patient_name, self.patient_age, self.patient_gender, self.patient_weight = p.patient_name, age_string(p.date_of_birth), p.gender, p.weight
        self.practitioner_name = practitioner_name(self.practitioner)
        pr = host.db.get_value("Healthcare Practitioner", self.practitioner, ["registration_number", "designation", "department"], as_dict=True) if self.practitioner else None
        if pr:
            self.prescriber_registration, self.medical_license_number = pr.registration_number, self.medical_license_number or pr.registration_number
            self.department = self.department or pr.department

    def validate_items(self):
        items = self.prescription_items or []
        if not items:
            host.throw(_("Prescribe at least one medication."))
        seen = set()
        for row in items:
            label = row.medication_name or row.medication or _("row {0}").format(row.idx)
            if not row.medication:
                host.throw(_("Row {0}: choose the medication.").format(row.idx))
            if row.medication in seen:
                host.throw(_("{0} appears twice. Combine the rows or change the frequency.").format(label))
            seen.add(row.medication)
            if not (row.dosage and row.frequency):
                host.throw(_("{0}: dosage and frequency are required.").format(label))
            if cint(row.duration) < 0 or flt(row.quantity) < 0 or cint(row.refills) < 0:
                host.throw(_("{0}: duration, quantity and refills cannot be negative.").format(label))
            if not flt(row.quantity):
                estimate = estimated_quantity(row)
                if estimate:
                    row.quantity = estimate
                    host.msgprint(_("{0}: quantity estimated as {1} (doses x days). Check it against the dose.").format(label, estimate), alert=True, indicator="orange")
        self.medication_count = len(items)

    def flag_controlled_drugs(self):
        controlled = [r for r in self.prescription_items or [] if cint(host.db.get_value("Healthcare Medication", r.medication, "controlled_substance"))]
        self.contains_controlled_substance = 1 if controlled else 0
        if controlled and self.prescription_type not in CONTROLLED_TYPES:
            self.prescription_type = "Controlled Substance"
        if controlled and any(cint(r.refills) for r in self.prescription_items):
            host.throw(_("A prescription containing a controlled drug cannot carry refills."))
        if controlled and cint(self.refills_allowed):
            host.throw(_("A prescription containing a controlled drug cannot allow refills."))

    def set_validity(self):
        self.valid_from = self.valid_from or self.prescription_date or nowdate()
        days = cint(self.prescription_validity_days) or 30
        self.valid_until = self.valid_until or add_days(self.valid_from, days)
        self.expiry_date = self.valid_until

    def warn_about_allergies(self):
        for row in self.prescription_items or []:
            hits = allergy_hits(self.patient, row.medication)
            if hits:
                host.msgprint(_("ALLERGY ALERT: {0} has a recorded allergy ({1}) that matches {2}.").format(self.patient_name or self.patient, ", ".join(hits), row.medication_name or row.medication), indicator="red")

    def check_interactions(self):
        found = interaction_hits(self.patient, [r.medication for r in self.prescription_items or []], exclude=("Prescription", self.name))
        doses = []
        for r in self.prescription_items or []:
            hours = frequency_hours(r.frequency)
            doses += dose_problems(self.patient, r, per_day=(24 / hours) if hours else None)
        found = found + [("Major", t) for t in doses]
        self.interaction_alert = "\n".join(t for _s, t in found) or None
        self.has_serious_interaction = 1 if any(sev in SERIOUS_INTERACTIONS for sev, _t in found) else 0
        if found:
            host.msgprint(_("SAFETY ALERT (interaction or dose):<br>{0}").format("<br>".join(t for _s, t in found)), indicator="red" if self.has_serious_interaction else "orange")

    def derive_status(self):
        if self.docstatus == 2:
            self.status = "Cancelled"
        elif self.docstatus == 0:
            self.status = "Draft"

    # ---- signing -----------------------------------------------------------------------------------------
    def before_submit(self):
        me = current_practitioner()
        require_valid_licence(self.practitioner)
        if me != self.practitioner and not policy.is_system_manager():
            host.throw(_("Only the prescriber ({0}) can sign this prescription.").format(self.practitioner_name or self.practitioner))
        blocked = []
        for row in self.prescription_items:
            hits = allergy_hits(self.patient, row.medication)
            if hits:
                blocked.append(f"{row.medication_name or row.medication}: {', '.join(hits)}")
            if not flt(row.quantity):
                host.throw(_("{0}: enter the quantity to dispense.").format(row.medication_name or row.medication))
        if cint(self.has_serious_interaction):
            blocked.append(self.interaction_alert)
        if blocked and not (strip_html(self.allergy_override_reason or "").strip() and self.allergy_override_by):
            host.throw(_("Recorded safety alerts (allergy, major interaction or dose limit):<br>{0}<br>Do not sign unless you document why it is safe (override reason and authorised by).").format("<br>".join(blocked)), title=_("Allergy"))
        if cint(self.contains_controlled_substance):
            if not strip_html(self.controlled_substance_justification or "").strip():
                host.throw(_("A controlled drug needs a written justification."))
            if not self.prescriber_registration:
                host.throw(_("A controlled drug needs the prescriber's registration number on their practitioner record."))
        elif not self.prescriber_registration:
            host.msgprint(_("The prescriber has no registration number on file. Add it so pharmacies can verify this prescription."), alert=True, indicator="orange")

    def on_submit(self):
        self.db_set("status", "Prescribed")
        self.notify_patient()

    def notify_patient(self):
        """Only the fact and the validity: no drug names are put in e-mail."""
        email = host.db.get_value("Healthcare Patient", self.patient, "email")
        if email:
            host.sendmail(recipients=[email], subject=_("Your prescription {0}").format(self.name),
                message=_("<p>Dear {0},</p><p>Prescription <b>{1}</b> has been issued by {2}. It is valid until {3}. Present it at your pharmacy.</p>").format(
                    host.escape_html(self.patient_name or ""), self.name, host.escape_html(self.practitioner_name or ""), self.valid_until), delayed=True)

    def on_cancel(self):
        if self.dispensing_status in ("Dispensed", "Partially Dispensed"):
            host.throw(_("This prescription has already been dispensed and cannot be cancelled."))
        self.db_set("status", "Cancelled")


@host.whitelist()
def get_patient_prescriptions(patient, limit=10):
    host.has_permission("Prescription", "read", throw=True)
    return host.get_list(
        "Prescription", filters={"patient": patient, "docstatus": ["!=", 2]},
        fields=["name", "name as prescription_number", "prescription_date", "practitioner_name", "status", "medication_count", "expiry_date"],
        order_by="prescription_date desc", limit_page_length=min(cint(limit) or 10, 100),
    )


@host.whitelist()
def send_to_pharmacy(prescription_name, pharmacy):
    doc = host.get_doc("Prescription", prescription_name)
    doc.check_permission("write")
    if doc.docstatus != 1 or doc.status != "Prescribed":
        host.throw(_("Only a signed prescription that has not been dispensed can be sent to a pharmacy."))
    if getdate(doc.valid_until) < getdate(nowdate()):
        host.throw(_("This prescription has expired."))
    doc.db_set({"pharmacy": pharmacy, "sent_to_pharmacy_on": now_datetime()})
    return "success"


@host.whitelist()
def mark_dispensed(prescription_name):
    """Pharmacy staff only. (The Pharmacy Dispensing record is the full audit trail; this keeps the prescription in step.)"""
    if not policy.can("pharmacy.dispense"):
        host.throw(_("Only pharmacy staff can record dispensing."), host.PermissionError)
    doc = host.get_doc("Prescription", prescription_name)
    if doc.docstatus != 1 or doc.status != "Prescribed":
        host.throw(_("Only a signed prescription that has not been dispensed can be marked dispensed."))
    if getdate(doc.valid_until) < getdate(nowdate()):
        host.throw(_("This prescription has expired."))
    doc.db_set({"status": "Dispensed", "dispensing_status": "Dispensed", "dispensed_by": host.session.user, "dispensed_date": nowdate()})
    return "success"
