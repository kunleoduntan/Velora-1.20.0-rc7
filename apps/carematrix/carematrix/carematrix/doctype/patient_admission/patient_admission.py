# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt


from carematrix import host, policy
from carematrix.host import _
from carematrix.utils import billing, hmo
from carematrix.utils import billing_math as bm

from carematrix.base import CareDocument as Document
from carematrix.host import cint, flt, get_datetime, now_datetime, strip_html, time_diff_in_seconds

from carematrix.carematrix.doctype.inpatient_record import inpatient_record as chart
from carematrix.utils import beds
from carematrix.utils.clinical import age_string, fill_blank, notify_practitioner, practitioner_name

ACTIVE_STATUSES = ("Admitted", "Under Observation", "Active")


class PatientAdmission(Document):
    def validate(self):
        self.fetch_patient_info()
        self.attending_physician = self.attending_physician or self.admitting_practitioner
        self.practitioner_name = practitioner_name(self.admitting_practitioner)
        self.attending_physician_name = practitioner_name(self.attending_physician)
        self.set_admission_datetime()
        self.fetch_bed_info()
        self.validate_ward_policy()
        self.validate_emergency_requirements()
        self.calculate_length_of_stay()
        self.calculate_billing_estimate()
        hmo.sync_admission_authorization(self)  # an approved admission authorisation, not a tick-box, decides "authorised"
        self.check_deposit()

    # ---- data ------------------------------------------------------------------------------
    def fetch_patient_info(self):
        info = host.db.get_value(
            "Healthcare Patient", self.patient, ["patient_name", "date_of_birth", "gender", "blood_group"], as_dict=True
        )
        if not info:
            return
        self.patient_name = info.patient_name
        fill_blank(self, {"patient_gender": info.gender, "patient_age": age_string(info.date_of_birth)})
        self.patient_blood_group = info.blood_group

        contacts = host.get_all(
            "Patient Emergency Contact",
            filters={"parent": self.patient, "parenttype": "Healthcare Patient"},
            fields=["contact_name", "phone", "is_primary"],
            order_by="is_primary desc, idx asc",
            limit_page_length=1,
        )
        if contacts:
            self.emergency_contact, self.emergency_contact_phone = contacts[0].contact_name, contacts[0].phone
        self.has_allergy = 1 if (strip_html(self.allergies or "").strip() or host.db.exists("Patient Allergy Item", {"parent": self.patient, "parenttype": "Healthcare Patient"})) else 0

    def set_admission_datetime(self):
        if self.admission_date and self.admission_time:
            self.admission_datetime = get_datetime(f"{self.admission_date} {self.admission_time}")
        if self.expected_discharge_date and self.admission_datetime:
            if get_datetime(self.expected_discharge_date).date() < get_datetime(self.admission_datetime).date():
                host.throw(_("Expected discharge date cannot be before the admission date."))

    def fetch_bed_info(self):
        if not self.bed:
            return
        bed = host.db.get_value(
            "Bed", self.bed, ["ward", "ward_name", "ward_type", "floor", "daily_rate", "is_isolation", "status", "admission", "is_active"], as_dict=True
        )
        if not bed:
            return
        if self.ward and bed.ward != self.ward:
            host.throw(_("Bed {0} belongs to ward {1}, not {2}.").format(self.bed, bed.ward, self.ward))
        self.ward = bed.ward
        fill_blank(self, {"bed_daily_rate": bed.daily_rate})
        self.isolation_bed = bed.is_isolation
        # advisory only: the authoritative, locked check happens when the admission is submitted
        if self.docstatus == 0 and bed.status not in ("Available", "Reserved") and bed.admission != self.name:
            host.msgprint(_("Bed {0} is currently {1}.").format(self.bed, bed.status), alert=True, indicator="orange")
        if cint(self.isolation_required) and not cint(bed.is_isolation):
            host.msgprint(_("Isolation is required but bed {0} is not an isolation bed.").format(self.bed), alert=True, indicator="orange")

    def validate_ward_policy(self):
        ward = host.db.get_value("Ward", self.ward, ["accepts_elective", "accepts_emergency", "gender_restrictions", "ward_name"], as_dict=True) if self.ward else None
        if not ward:
            return
        if ward.gender_restrictions == "Male Only" and self.patient_gender == "Female":
            host.throw(_("{0} admits male patients only.").format(ward.ward_name))
        if ward.gender_restrictions == "Female Only" and self.patient_gender == "Male":
            host.throw(_("{0} admits female patients only.").format(ward.ward_name))
        if self.admission_type == "Elective" and not cint(ward.accepts_elective):
            host.throw(_("{0} does not accept elective admissions.").format(ward.ward_name))
        if self.admission_type == "Emergency" and not cint(ward.accepts_emergency):
            host.msgprint(_("{0} does not normally accept emergency admissions.").format(ward.ward_name), alert=True, indicator="orange")

    def validate_emergency_requirements(self):
        if self.admission_type == "Emergency" and not strip_html(self.emergency_notes or "").strip():
            host.msgprint(_("Emergency admission: please record handover notes."), alert=True, indicator="orange")
        self.primary_diagnosis = self.provisional_diagnosis or strip_html(self.admitting_diagnosis or "").strip()[:140]

    # ---- calculations ----------------------------------------------------------------------
    def calculate_length_of_stay(self):
        if not self.admission_datetime:
            return
        end = get_datetime(self.discharge_datetime) if self.discharge_datetime else now_datetime()
        hours = max(0, time_diff_in_seconds(end, get_datetime(self.admission_datetime)) / 3600)
        self.length_of_stay_hours = round(hours, 1)
        self.length_of_stay_days = max(1, round(hours / 24, 1))
        days, rem = divmod(int(hours), 24)
        self.length_of_stay_display = f"{days}d {rem}h" if days and rem else f"{days}d" if days else f"{rem}h"

    def calculate_billing_estimate(self):
        days = flt(self.length_of_stay_days) or 1
        self.bed_charge_total = round(flt(self.bed_daily_rate) * days, 2)
        self.estimated_total = round(self.bed_charge_total + flt(self.nursing_fee) + flt(self.attending_physician_fee) + flt(self.other_charges), 2)
        if self.insurance_company:
            pct = flt(self.insurance_coverage_percentage)
            if not pct:
                pct = flt(host.db.get_value("Healthcare Insurance Company", self.insurance_company, "default_coverage_percentage")) or 80
            self.estimated_insurance_coverage = round(self.estimated_total * pct / 100, 2)
        else:
            self.estimated_insurance_coverage = 0
        self.patient_liability_estimate = round(self.estimated_total - flt(self.estimated_insurance_coverage), 2)

    # ---- lifecycle -------------------------------------------------------------------------
    def check_deposit(self, enforce=False):
        """Work out the deposit and, when the admission is being issued, insist on it (or an approved waiver). An emergency admission is never held up for money."""
        required = billing.admission_deposit_required(self)
        paid = billing.deposits_received(admission=self.name) if self.name and not self.is_new() else 0.0
        self.deposit_required, self.deposit_paid = required, paid
        if cint(self.deposit_waived):
            if not strip_html(self.deposit_waiver_reason or "").strip():
                host.throw(_("Give the reason for waiving the deposit."))
            if not self.deposit_waiver_approved_by:
                host.throw(_("A waived deposit needs a second person's approval."))
            if self.deposit_waiver_approved_by in (self.owner, host.session.user) and not policy.is_system_manager():
                host.throw(_("The waiver must be approved by someone other than the person who is admitting the patient."))
            if not policy.can("deposit.waive", self.deposit_waiver_approved_by):
                host.throw(_("{0} cannot approve a deposit waiver.").format(self.deposit_waiver_approved_by))
        self.deposit_status = bm.deposit_status(required, paid, cint(self.deposit_waived))
        if enforce and self.deposit_status == "Outstanding":
            host.throw(_("A deposit of {0} is required before admission ({1} received). Take the deposit or have the waiver approved.").format(required, paid), title=_("Admission deposit"))

    def before_submit(self):
        self.check_deposit(enforce=True)
        if not cint(self.admission_consent_obtained):
            host.throw(_("Record that admission consent was obtained before submitting the admission."))
        if not strip_html(self.admitting_diagnosis or "").strip() and self.admission_type != "Emergency":
            host.throw(_("Admitting diagnosis is required."))

    def on_submit(self):
        # the bed is locked, re-checked and occupied in one step, so two admissions can never share a bed
        beds.assign_bed(self.bed, self.name, self.patient, self.patient_name, self.attending_physician, self.primary_diagnosis)
        self.db_set("admission_status", "Admitted")
        chart.create_for_admission(self.name)
        self.notify_admission()

    def notify_admission(self):
        manager = host.db.get_value("Ward", self.ward, "ward_manager")
        email = host.user_email(manager) if manager else None
        flags = []
        if self.admission_type == "Emergency":
            flags.append(_("EMERGENCY ADMISSION"))
        if cint(self.isolation_required):
            flags.append(_("ISOLATION REQUIRED"))
        if email:
            host.sendmail(
                recipients=[email],
                subject=_("Patient admitted: {0} to {1}").format(self.patient_name, self.ward_name or self.ward),
                message=_("<p><b>{0}</b> ({1}, {2}) admitted to {3} / {4}.<br>Admission {5} | Diagnosis: {6}<br>{7}</p>").format(
                    self.patient_name, self.patient_age or "-", self.patient_gender or "-", self.ward_name or self.ward, self.bed,
                    self.name, self.primary_diagnosis or "-", " | ".join(flags),
                ),
                delayed=True,
            )
        notify_practitioner(
            self.attending_physician,
            _("New admission: {0}").format(self.patient_name),
            _("<p>You are the attending physician for <b>{0}</b>, admitted to {1} / {2}.</p>").format(self.patient_name, self.ward_name or self.ward, self.bed),
        )

    def on_cancel(self):
        if self.admission_status in ("Discharged", "Transferred"):
            host.throw(_("A discharged admission cannot be cancelled."))
        if host.db.exists("Patient Discharge", {"admission": self.name, "docstatus": 1}):
            host.throw(_("Cancel the discharge first."))
        self.db_set("admission_status", "Cancelled")
        chart.close_for_admission(self.name)
        if self.bed:
            beds.release_bed(self.bed, self.name, _("Admission cancelled"), next_status="Available")


@host.whitelist()
def get_active_admissions(ward=None, acuity=None):
    filters = {"admission_status": ["in", list(ACTIVE_STATUSES)], "docstatus": 1}
    if ward:
        filters["ward"] = ward
    if acuity:
        filters["acuity_level"] = acuity
    rows = host.get_list(
        "Patient Admission",
        filters=filters,
        fields=[
            "name", "patient", "patient_name", "patient_age", "patient_gender", "ward", "ward_name", "bed", "admission_datetime",
            "primary_diagnosis", "attending_physician_name", "acuity_level", "length_of_stay_display", "expected_discharge_date",
            "isolation_required", "admission_type",
        ],
    )
    # "1 - Critical" sorts first; unrated admissions last; then longest stay first
    return sorted(rows, key=lambda r: (r.acuity_level or "9", str(r.admission_datetime or "")))


@host.whitelist()
def transfer_bed(admission, new_bed, reason=None):
    doc = host.get_doc("Patient Admission", admission)
    doc.check_permission("write")
    if doc.docstatus != 1 or doc.admission_status not in ACTIVE_STATUSES:
        host.throw(_("Only a current, submitted admission can be moved to another bed."))
    new = host.db.get_value("Bed", new_bed, ["ward", "ward_name", "ward_type", "floor", "daily_rate", "is_isolation"], as_dict=True)
    if not new:
        host.throw(_("Bed {0} does not exist.").format(new_bed))
    old_bed, old_ward = doc.bed, doc.ward
    doc.ward = new.ward
    try:
        doc.validate_ward_policy()
    finally:
        doc.ward = old_ward
    beds.transfer(admission, doc.patient, doc.patient_name, old_bed, new_bed, reason, doc.attending_physician, doc.primary_diagnosis)
    host.db.set_value(
        "Patient Admission", admission,
        {"bed": new_bed, "ward": new.ward, "ward_name": new.ward_name, "ward_type": new.ward_type, "floor": new.floor, "isolation_bed": new.is_isolation, "bed_daily_rate": flt(new.daily_rate)},
    )
    doc.add_comment("Info", _("Bed transfer from {0} to {1}. Reason: {2}").format(old_bed, new_bed, reason or "-"))
    return {"status": "transferred", "new_bed": new_bed, "new_ward": new.ward}


@host.whitelist()
def issue_interim_bill(admission):
    """Issue the admission's running bill now (the cashier's action for a long stay)."""
    host.has_permission("Patient Invoice", "create", throw=True)
    from carematrix.utils import charges

    return charges.issue_interim_invoice(admission)
