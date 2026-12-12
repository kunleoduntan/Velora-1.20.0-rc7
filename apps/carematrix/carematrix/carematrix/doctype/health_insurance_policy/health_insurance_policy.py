# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Health Insurance Policy: a patient's insurance cover (the record billing uses to share a bill between insurer and patient).

Coverage % is what the insurer pays of a covered line; co-pay % is the patient's co-payment on that covered part, so the insurer pays coverage% x (1 - co-pay%).
Benefit used is recomputed from the patient's submitted invoices (never typed): see carematrix.utils.billing.refresh_utilisation."""


from carematrix import host, policy
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import add_days, cint, date_diff, flt, getdate, nowdate

from carematrix.utils import billing


class HealthInsurancePolicy(Document):
    def validate(self):
        self.apply_plan()
        self.check_enrollee()
        self.fetch_names()
        self.validate_dates()
        self.validate_limits()
        self.waiting_ends = add_days(self.start_date, cint(self.general_waiting_days)) if (self.start_date and cint(self.general_waiting_days)) else None
        self.update_policy_status()
        self.one_primary_policy()

    def apply_plan(self):
        """A policy takes what it leaves blank from its HMO plan, and is 'capitated' when the HMO pays capitation and we are the primary care provider."""
        hmo_row = host.db.get_value("Healthcare Insurance Company", self.insurance_company, ["pays_capitation"], as_dict=True) if self.insurance_company else None
        self.capitated = 1 if (hmo_row and cint(hmo_row.pays_capitation) and cint(self.is_our_facility_pcp)) else 0
        if not self.hmo_plan:
            return
        plan = host.db.get_value("HMO Plan", self.hmo_plan, ["hmo", "is_active", "coverage_percentage", "copay_percentage", "annual_benefit_limit", "inpatient_limit", "outpatient_limit", "maternity_limit", "dental_limit", "optical_limit", "pharmacy_limit",
            "general_waiting_days", "preauthorization_required"], as_dict=True)
        if plan.hmo != self.insurance_company:
            host.throw(_("That plan belongs to {0}, not {1}.").format(plan.hmo, self.insurance_company))
        if not cint(plan.is_active) and self.is_new():
            host.throw(_("That plan is no longer offered."))
        from carematrix.utils import hmo

        for field, value in hmo.plan_fills(self.as_dict(), plan).items():
            self.set(field, value)

    def check_enrollee(self):
        """The HMO's member number identifies one person: the same number on two patients is an identity or fraud problem."""
        if self.enrollee_id and self.insurance_company:
            other = host.db.get_value("Health Insurance Policy", {"insurance_company": self.insurance_company, "enrollee_id": self.enrollee_id, "patient": ["!=", self.patient], "docstatus": ["<", 2], "policy_status": ["in", ["Active", "Pending"]]}, "name")
            if other:
                host.throw(_("Enrollee ID {0} is already on another patient's active policy ({1}).").format(self.enrollee_id, other))

    def fetch_names(self):
        self.patient_name = host.db.get_value("Healthcare Patient", self.patient, "patient_name")
        self.insurance_company_name = self.insurance_company

    def validate_dates(self):
        if self.start_date and self.expiry_date and getdate(self.start_date) >= getdate(self.expiry_date):
            host.throw(_("The policy must expire after it starts."))

    def validate_limits(self):
        for field in ("coverage_percentage", "copay_percentage"):
            if not 0 <= flt(self.get(field)) <= 100:
                host.throw(_("{0} must be between 0 and 100.").format(host.label(self.doctype, field)))
        for field in ("annual_benefit_limit", "annual_deductible", "out_of_pocket_maximum", "inpatient_limit", "outpatient_limit", "maternity_limit", "pharmacy_limit", "premium_amount"):
            if flt(self.get(field)) < 0:
                host.throw(_("{0} cannot be negative.").format(host.label(self.doctype, field)))

    def update_policy_status(self):
        """Cancelled and Suspended are decisions; Expired and Pending follow the dates; otherwise Active."""
        if self.policy_status in ("Cancelled", "Suspended"):
            return
        today = getdate(nowdate())
        self.policy_status = "Expired" if (self.expiry_date and getdate(self.expiry_date) < today) else "Pending" if (self.start_date and getdate(self.start_date) > today) else "Active"

    def one_primary_policy(self):
        """Billing uses the primary policy. Making this one primary makes the patient's others secondary."""
        if cint(self.is_primary) and self.patient:
            for other in host.get_all("Health Insurance Policy", filters={"patient": self.patient, "is_primary": 1, "name": ["!=", self.name or ""], "docstatus": ["!=", 2]}, pluck="name"):
                host.db.set_value("Health Insurance Policy", other, "is_primary", 0)

    def is_valid_for_date(self, service_date=None):
        on = getdate(service_date or nowdate())
        return self.policy_status == "Active" and getdate(self.start_date) <= on <= getdate(self.expiry_date)

    def on_submit(self):
        self.db_set("policy_status", "Active" if self.is_valid_for_date() else self.policy_status)
        billing.refresh_utilisation(self.name)


def expire_policies():
    """Daily: policies past their expiry date stop being offered to billing."""
    for name in host.get_all("Health Insurance Policy", filters={"policy_status": "Active", "expiry_date": ["<", nowdate()]}, pluck="name"):
        host.db.set_value("Health Insurance Policy", name, "policy_status", "Expired")


@host.whitelist()
def get_patient_policies(patient):
    host.has_permission("Health Insurance Policy", "read", throw=True)
    return host.get_all("Health Insurance Policy", filters={"patient": patient, "policy_status": "Active", "docstatus": 1},
        fields=["name", "policy_number", "insurance_company", "coverage_percentage", "annual_benefit_limit", "remaining_benefit", "expiry_date", "copay_percentage", "annual_deductible", "preauthorization_required", "is_primary"])


@host.whitelist()
def verify_coverage(policy, service, service_date=None):
    """Would this policy cover this service today, and on what terms."""
    host.has_permission("Health Insurance Policy", "read", throw=True)
    doc = host.get_doc("Health Insurance Policy", policy)
    if not doc.is_valid_for_date(service_date):
        return {"covered": False, "reason": _("The policy is not active on that date.")}
    if flt(doc.annual_benefit_limit) > 0 and flt(doc.remaining_benefit) <= 0:
        return {"covered": False, "reason": _("The annual benefit limit has been used up.")}
    category, needs_auth = host.db.get_value("Healthcare Service", service, ["service_category", "requires_preauthorization"]) or (None, 0)
    if category in [e.service_category for e in doc.exclusions or []]:
        return {"covered": False, "reason": _("{0} is excluded by this policy.").format(category)}
    return {"covered": True, "coverage_percentage": doc.coverage_percentage, "copay_percentage": doc.copay_percentage, "requires_preauth": bool(cint(doc.preauthorization_required) or cint(needs_auth)), "remaining_benefit": doc.remaining_benefit}
