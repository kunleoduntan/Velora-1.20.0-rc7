# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Patient Immunization Record: one dose of one vaccine, given to one patient.

  * A vaccine past its expiry on the day it is given is refused. When the batch is on the stock record, the dose is taken from that batch (so an expired or quarantined
    batch cannot be used, and the stock stays right); cancelling puts it back.
  * A duplicate or impossible dose number is refused; a skipped dose, a patient who is too young, or a dose too soon after the last are shown as warnings for the clinician.
  * Consent is needed before the record is signed; a reaction must be described, and a severe one is passed to the quality team and flagged for reporting.
  * Nothing about the vaccine goes in a reminder e-mail."""


from carematrix import host, policy
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import add_days, cint, flt, getdate, nowdate, strip_html

from carematrix.utils import billing, charges, records, stock
from carematrix.utils.clinical import age_string, require_valid_licence

SEVERE = ("Severe", "Life-threatening")


class PatientImmunizationRecord(Document):
    def validate(self):
        self.fetch_patient()
        self.validate_dates()
        self.check_dose()
        self.set_series()
        self.validate_reaction()

    def fetch_patient(self):
        p = host.db.get_value("Healthcare Patient", self.patient, ["patient_name", "date_of_birth", "gender"], as_dict=True)
        if not p:
            return
        self.patient_name, self.patient_gender, self.patient_dob, self.patient_age = p.patient_name, p.gender, p.date_of_birth, age_string(p.date_of_birth)
        if p.date_of_birth and self.immunization_date:
            from carematrix.carematrix.doctype.healthcare_patient.healthcare_patient import completed_years

            self.patient_age_years = completed_years(p.date_of_birth, self.immunization_date)
            self.age_at_vaccination = age_string(p.date_of_birth, self.immunization_date)
        self.vaccine_name = self.vaccine_name or host.db.get_value("Healthcare Medication", self.vaccine, "medication_name")

    def validate_dates(self):
        if getdate(self.immunization_date) > getdate(nowdate()):
            host.throw(_("The vaccination date cannot be in the future."))
        if self.expiry_date and getdate(self.expiry_date) < getdate(self.immunization_date):
            host.throw(_("This vaccine batch expired on {0}, before it was given. Do not use expired vaccine.").format(self.expiry_date), title=_("Expired vaccine"))
        if self.consent_date and getdate(self.consent_date) > getdate(self.immunization_date):
            host.throw(_("Consent cannot be recorded after the vaccine was given."))

    def previous_doses(self):
        return host.get_all("Patient Immunization Record", filters={"patient": self.patient, "vaccine": self.vaccine, "docstatus": 1, "name": ["!=", self.name or ""]}, fields=["dose_number", "immunization_date"])

    def check_dose(self):
        prev = self.previous_doses()
        last = max((getdate(p.immunization_date) for p in prev), default=None)
        weeks = (getdate(self.immunization_date) - getdate(self.patient_dob)).days / 7 if self.patient_dob else None
        blocks, warnings = records.dose_issues(dose_number=cint(self.dose_number), total_doses=cint(self.total_doses_required), previous_doses=[cint(p.dose_number) for p in prev], age_weeks=weeks,
            minimum_age_weeks=cint(self.minimum_age_weeks), days_since_previous=(getdate(self.immunization_date) - last).days if last else None, minimum_interval_days=cint(self.minimum_interval_days))
        if blocks:
            host.throw("<br>".join(blocks), title=_("Dose"))
        if warnings:
            host.msgprint("<br>".join(warnings), title=_("Check this dose"), indicator="orange")

    def set_series(self):
        total = cint(self.total_doses_required)
        self.series_complete = 1 if (total and cint(self.dose_number) >= total) else 0
        self.completion_status = "Complete" if self.series_complete else "Incomplete"
        self.next_dose_date = add_days(self.immunization_date, cint(self.interval_days)) if (not self.series_complete and cint(self.interval_days)) else None
        self.next_dose_due = str(self.next_dose_date) if self.next_dose_date else None
        self.overdue = 1 if (self.next_dose_date and getdate(self.next_dose_date) < getdate(nowdate()) and self.docstatus == 1) else 0

    def validate_reaction(self):
        if cint(self.adverse_reaction) and not (strip_html(self.reaction_details or "").strip() and self.reaction_severity):
            host.throw(_("Describe the reaction and its severity."))

    # ---- signing --------------------------------------------------------------------------------------------
    def before_submit(self):
        if not cint(self.consent_obtained):
            host.throw(_("Record that consent was obtained before signing the vaccination record."))
        if self.patient_age_years is not None and cint(self.patient_age_years) < 18 and self.relationship_to_patient in (None, "", "Self"):
            host.throw(_("The patient is under 18: record the parent or guardian who gave consent."))
        require_valid_licence(self.administered_by)
        self.take_from_stock()

    def take_from_stock(self):
        """The dose comes off the batch when the batch is on the stock record. Expired or quarantined stock is refused by the stock service."""
        item = stock.item_of(self.vaccine, required=False)
        batch = host.db.get_value("Batch", {"item_code": item, "batch_number": self.batch_number}, "name") if item else None
        if not (item and batch):
            host.msgprint(_("Batch {0} is not in ERP stock for this vaccine, so no stock was reduced (for example a campaign supply).").format(self.batch_number), alert=True, indicator="orange")
            return
        ref = f"{self.doctype} {self.name or 'new'}"
        if cint(self.free_of_charge):
            if not self.free_issue_reason:
                host.throw(_("Give the reason this vaccine is given free of charge."))
            entry = stock.consume(warehouse=None, lines=[{"item_code": item, "quantity": 1, "batch": batch, "note": ref}], reference=ref, expense_account=self.free_issue_account,
                                  remarks=_("Free vaccination of {0}: {1}").format(self.patient, self.free_issue_reason))
            self.stock_batch, self.stock_deducted, self.stock_entry = batch, 1, entry
            return
        note = stock.issue(patient=self.patient, warehouse=None, lines=[{"medication": self.vaccine, "quantity": 1, "batch": batch, "rate": flt(host.db.get_value("Healthcare Medication", self.vaccine, "selling_price"))}],
                           reference=ref, remarks=_("Vaccination of {0}").format(self.patient))
        self.stock_batch, self.stock_deducted, self.delivery_note = batch, 1, note

    def on_submit(self):
        self.update_patient_summary()
        if cint(self.stock_deducted) and not cint(self.free_of_charge):     # the dose that left ERP stock is billed from this record, like a dispensed medicine
            price = flt(host.db.get_value("Healthcare Medication", self.vaccine, "selling_price"))
            charges.safely("vaccination charge", lambda: billing.add_charge(patient=self.patient, kind="Pharmacy", key=self.vaccine, description=self.vaccine_name or self.vaccine, qty=1, rate=price,
                source_doctype=self.doctype, source_name=self.name, line_key=f"{self.doctype}|{self.name}|dose", service_date=self.immunization_date))
        if cint(self.adverse_reaction) and self.reaction_severity in SEVERE:
            self.escalate_reaction()

    def on_cancel(self):
        if cint(self.stock_deducted):
            stock.reverse(self.delivery_note)
            stock.reverse_entry(self.stock_entry)
            charges.safely("remove vaccination charge", lambda: billing.remove_charges(self.doctype, self.name))
        self.update_patient_summary()

    def update_patient_summary(self):
        rows = host.get_all("Patient Immunization Record", filters={"patient": self.patient, "docstatus": 1}, fields=["vaccine_name", "series_complete"])
        names = sorted({r.vaccine_name for r in rows if r.vaccine_name})
        done = sorted({r.vaccine_name for r in rows if cint(r.series_complete) and r.vaccine_name})
        host.db.set_value("Healthcare Patient", self.patient, {"immunizations_count": len(names), "completed_immunizations": ", ".join(done)})

    def escalate_reaction(self):
        """A severe reaction goes to the quality team now, and is flagged for the national adverse-event-following-immunisation report."""
        self.db_set("reported_to_authority", 0)
        for user in policy.users_for("notify.quality", limit=3):
            host.assign_task(user, self.doctype, self.name, _("Severe reaction after a vaccination ({0}): review and report to the authority.").format(self.name), "High")


def mark_overdue_and_remind():
    """Daily: flag doses that were due and not given, and send each family ONE reminder for a dose due within a week (no vaccine named)."""
    today = getdate(nowdate())
    for r in host.get_all("Patient Immunization Record", filters={"docstatus": 1, "series_complete": 0, "next_dose_date": ["<", nowdate()]}, fields=["name", "patient", "vaccine", "next_dose_date"]):
        given_since = host.db.exists("Patient Immunization Record", {"patient": r.patient, "vaccine": r.vaccine, "docstatus": 1, "immunization_date": [">", r.next_dose_date]})
        host.db.set_value("Patient Immunization Record", r.name, "overdue", 0 if given_since else 1, update_modified=False)
    sent = 0
    for r in host.get_all("Patient Immunization Record", filters={"docstatus": 1, "series_complete": 0, "reminder_sent": 0, "next_dose_date": ["between", [nowdate(), add_days(nowdate(), 7)]]}, fields=["name", "patient", "patient_name", "next_dose_date"]):
        email = host.db.get_value("Healthcare Patient", r.patient, "email")
        if not email:
            continue
        host.sendmail(recipients=[email], subject=_("A vaccination is due"), delayed=True, message=_("<p>Dear {0},</p><p>A vaccination is due on <b>{1}</b>. Please contact the hospital to book.</p>").format(host.escape_html(r.patient_name or ""), r.next_dose_date))
        host.db.set_value("Patient Immunization Record", r.name, "reminder_sent", 1, update_modified=False)
        sent += 1
    return sent


@host.whitelist()
def get_immunization_schedule(patient):
    """A patient's vaccinations with their status: Complete, Overdue (dose due and not given) or Upcoming."""
    host.has_permission("Patient Immunization Record", "read", throw=True)
    rows = host.get_all("Patient Immunization Record", filters={"patient": patient, "docstatus": 1}, fields=["vaccine_name", "dose_number", "total_doses_required as total_doses_in_series", "immunization_date as administration_date",
        "next_dose_date as next_dose_due", "series_complete", "lot_number", "overdue"], order_by="immunization_date desc")
    today = getdate(nowdate())
    for r in rows:
        if cint(r.series_complete):
            r["status"] = "Complete"
        elif r.next_dose_due and getdate(r.next_dose_due) < today:
            r["status"], r["days_overdue"] = "Overdue", (today - getdate(r.next_dose_due)).days
        elif r.next_dose_due:
            r["status"], r["days_until"] = "Upcoming", (getdate(r.next_dose_due) - today).days
    return rows
