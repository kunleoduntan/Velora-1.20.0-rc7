# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Prescription Refill Request: a patient (or the pharmacy) asking for another supply on an existing prescription.

A refill is a prescribing decision, so a prescriber must authorise it: nothing is approved automatically. A controlled drug or an expired
prescription cannot be refilled (a new prescription is needed). Each approval grants one more full quantity, which Pharmacy Dispensing then honours."""


from carematrix import host, policy
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import cint, date_diff, flt, getdate, now_datetime, nowdate, strip_html

from carematrix.utils.clinical import age_string, current_practitioner, practitioner_name

OPEN = ("Pending", "Under Review")


def refills_used(prescription, medication, exclude=None):
    filters = {"original_prescription": prescription, "medication": medication, "refill_approved": 1}
    if exclude:
        filters["name"] = ["!=", exclude]
    return host.db.count("Prescription Refill Request", filters)


class PrescriptionRefillRequest(Document):
    def validate(self):
        self.fetch_people()
        self.validate_eligibility()
        self.requires_practitioner_review = 1
        self.requested_date = self.requested_date or now_datetime()
        if self.requested_date and self.expected_pickup_date:
            self.days_until_pickup = date_diff(self.expected_pickup_date, getdate(self.requested_date))
        self.status = self.status or "Pending"

    def fetch_people(self):
        p = host.db.get_value("Healthcare Patient", self.patient, ["patient_name", "date_of_birth", "mobile"], as_dict=True)
        if p:
            self.patient_name, self.patient_age = p.patient_name, age_string(p.date_of_birth)
            self.patient_mobile = self.patient_mobile or p.mobile
        self.medication_name = host.db.get_value("Healthcare Medication", self.medication, "medication_name")
        self.medication_list_summary = self.medication_name

    def validate_eligibility(self):
        if self.status not in OPEN and not self.is_new():
            return  # a decided request is not re-judged
        rx = host.db.get_value("Prescription", self.original_prescription, ["patient", "practitioner", "prescription_date", "valid_until", "status", "docstatus"], as_dict=True)
        if not rx:
            host.throw(_("The original prescription does not exist."))
        if rx.patient != self.patient:
            host.throw(_("The original prescription belongs to a different patient."))
        if rx.docstatus != 1 or rx.status == "Cancelled":
            host.throw(_("The original prescription is not an active, signed prescription."))
        item = host.db.get_value("Consultation Prescription Item", {"parent": self.original_prescription, "parenttype": "Prescription", "medication": self.medication}, ["quantity", "refills"], as_dict=True)
        if not item:
            host.throw(_("{0} is not on the original prescription.").format(self.medication_name or self.medication))
        if cint(host.db.get_value("Healthcare Medication", self.medication, "controlled_substance")):
            host.throw(_("A controlled drug cannot be refilled. The patient needs a new prescription."))
        if rx.valid_until and getdate(rx.valid_until) < getdate(nowdate()):
            host.throw(_("The original prescription expired on {0}. The patient needs a new prescription.").format(rx.valid_until))
        left = cint(item.refills) - refills_used(self.original_prescription, self.medication, exclude=self.name)
        if left <= 0:
            host.throw(_("No refills are left on this prescription for {0}.").format(self.medication_name or self.medication))
        if flt(self.quantity_requested) > flt(item.quantity):
            host.throw(_("A refill cannot be more than the original quantity ({0}).").format(item.quantity))
        if self.is_new() and host.db.exists("Prescription Refill Request", {"original_prescription": self.original_prescription, "medication": self.medication, "status": ["in", list(OPEN)]}):
            host.throw(_("There is already an open refill request for this medication on this prescription."))
        self.update({"prescribed_by": rx.practitioner, "practitioner_name": practitioner_name(rx.practitioner), "original_prescription_date": rx.prescription_date,
            "original_prescription_expiry": rx.valid_until, "refills_remaining": left})

    def after_insert(self):
        user = host.db.get_value("Healthcare Practitioner", self.prescribed_by, "user") if self.prescribed_by else None
        if user:
            host.assign_task(user, self.doctype, self.name, _("Review refill request {0}.").format(self.name), "High" if self.urgency != "Routine" else "Medium")

    # ---- the prescriber's decision -----------------------------------------------------------------------
    def _reviewer(self):
        me = current_practitioner()
        if not me or not policy.can("refill.review"):
            host.throw(_("Only a doctor can decide a refill request."))
        return me

    @host.whitelist()
    def start_review(self):
        self.check_permission("write")
        me = self._reviewer()
        if self.status != "Pending":
            host.throw(_("Only a pending request can be taken for review."))
        self.db_set({"status": "Under Review", "reviewed_by": me, "review_date": now_datetime()})
        return {"status": "Under Review"}

    @host.whitelist()
    def approve(self, notes=None, refills_authorized=1):
        self.check_permission("write")
        me = self._reviewer()
        if self.status not in OPEN:
            host.throw(_("This request has already been decided."))
        self.validate_eligibility()
        self.db_set({"status": "Approved", "refill_approved": 1, "refills_authorized": min(max(cint(refills_authorized), 1), 1), "approval_date": now_datetime(), "authorized_by": me,
            "authorization_date": now_datetime(), "reviewed_by": self.reviewed_by or me, "review_date": self.review_date or now_datetime(), "review_notes": notes})
        from carematrix.carematrix.doctype.pharmacy_dispensing.pharmacy_dispensing import recompute_prescription

        recompute_prescription(self.original_prescription)  # the approval re-opens the prescription for dispensing
        self.notify_patient(_("Your refill request {0} was approved. You can collect it from the pharmacy.").format(self.name))
        return {"status": "Approved"}

    @host.whitelist()
    def deny(self, reason):
        self.check_permission("write")
        me = self._reviewer()
        if self.status not in OPEN:
            host.throw(_("This request has already been decided."))
        if not strip_html(reason or "").strip():
            host.throw(_("Give the reason for denying the refill."))
        self.db_set({"status": "Denied", "rejection_reason": reason, "reviewed_by": me, "review_date": now_datetime()})
        self.notify_patient(_("Your refill request {0} was not approved. Please contact the hospital to arrange a review.").format(self.name))
        return {"status": "Denied"}

    def notify_patient(self, text):
        """No drug names or clinical reasons in e-mail."""
        email = host.db.get_value("Healthcare Patient", self.patient, "email")
        if email:
            host.sendmail(recipients=[email], subject=_("Refill request {0}").format(self.name), message=f"<p>{host.escape_html(text)}</p>", delayed=True)


@host.whitelist()
def approve_refill(refill_request_name, notes=""):
    host.get_doc("Prescription Refill Request", refill_request_name).check_permission("write")
    host.get_doc("Prescription Refill Request", refill_request_name).approve(notes)
    return "success"


@host.whitelist()
def reject_refill(refill_request_name, reason):
    host.get_doc("Prescription Refill Request", refill_request_name).check_permission("write")
    host.get_doc("Prescription Refill Request", refill_request_name).deny(reason)
    return "success"


@host.whitelist()
def get_patient_refill_history(patient, limit=10):
    host.has_permission("Prescription Refill Request", "read", throw=True)
    return host.get_list(
        "Prescription Refill Request", filters={"patient": patient},
        fields=["name", "name as refill_request_number", "requested_date", "medication_name as medication_list_summary", "status", "original_prescription", "practitioner_name"],
        order_by="requested_date desc", limit_page_length=min(cint(limit) or 10, 100),
    )
