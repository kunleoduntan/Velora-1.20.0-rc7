# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""HMO Verification: the record that an enrollee's eligibility was checked with the HMO: who, how, when, and the HMO's reference.
A bill for an HMO patient is not issued without a valid one (see Patient Invoice)."""


from carematrix import host, policy
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import cint, get_datetime, getdate, now_datetime, strip_html

from carematrix.utils import hmo


class HMOVerification(Document):
    def validate(self):
        pol = host.db.get_value("Health Insurance Policy", self.health_insurance_policy, ["patient", "insurance_company", "enrollee_id", "hmo_plan", "policy_status"], as_dict=True)
        if not pol:
            host.throw(_("Choose the patient's policy."))
        if pol.patient != self.patient:
            host.throw(_("That policy belongs to a different patient."))
        self.patient_name = host.db.get_value("Healthcare Patient", self.patient, "patient_name")
        self.hmo, self.enrollee_id = pol.insurance_company, pol.enrollee_id
        self.verified_by = self.verified_by or host.session.user
        self.verification_datetime = self.verification_datetime or now_datetime()
        if get_datetime(self.verification_datetime) > now_datetime():
            host.throw(_("A verification cannot be dated in the future."))
        self.valid_until = self.valid_until or hmo.end_of_day(self.verification_datetime)
        if get_datetime(self.valid_until) < get_datetime(self.verification_datetime):
            host.throw(_("The verification cannot expire before it was made."))
        if self.result in hmo.GOOD_RESULTS and not ((self.hmo_reference or "").strip() or (self.method == "Card and ID Check" and cint(self.photo_checked))):
            host.throw(_("Record the HMO's verification reference (or, for a card check, tick that the identity was checked against the card or photo)."))
        if self.result == "Not Eligible" and not strip_html(self.notes or "").strip():
            host.throw(_("Say why the HMO reported the enrollee as not eligible."))
        if self.plan_confirmed and host.db.get_value("HMO Plan", self.plan_confirmed, "hmo") != self.hmo:
            host.throw(_("That plan belongs to a different HMO."))
        if self.referral_valid_until and not self.referral_code:
            host.throw(_("A referral validity date needs the referral code."))

    def on_update(self):
        state = hmo.verification_state(self.result, self.valid_until, now_datetime())
        host.db.set_value("Health Insurance Policy", self.health_insurance_policy, {"last_verified_on": self.verification_datetime, "verification_status": state if state != "Not Verified" else "Not Verified"}, update_modified=False)
        if self.plan_confirmed:
            host.db.set_value("Health Insurance Policy", self.health_insurance_policy, "hmo_plan", self.plan_confirmed, update_modified=False)


@host.whitelist()
def get_verification_state(patient):
    """Is this patient's HMO cover verified for today? (the front desk screens use it)."""
    host.has_permission("HMO Verification", "read", throw=True)
    problem = hmo.verification_problem(patient)
    return {"verified": problem is None, "problem": problem}
