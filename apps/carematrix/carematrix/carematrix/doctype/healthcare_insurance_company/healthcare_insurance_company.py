# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt


from carematrix import host
from carematrix.host import _
from carematrix.host import cint
from carematrix.base import CareDocument as Document
from carematrix.host import date_diff, flt

APPROVED_STATES = ("Approved", "Partially Approved", "Paid")


class HealthcareInsuranceCompany(Document):
    def validate(self):
        self.check_hospital_terms()
        self.validate_emails()
        self.validate_percentages()
        self.set_default_copay()

    def check_hospital_terms(self):
        """The hospital-side terms must be usable: capitation needs a rate and the services it covers; hours and days cannot be negative."""
        from carematrix.host import cint, flt

        if cint(self.pays_capitation):
            if flt(self.capitation_rate) <= 0:
                host.throw(_("Set the capitation rate per life for this HMO."))
            if not self.get("capitated_categories"):
                host.throw(_("List the services capitation covers (for example consultations and basic laboratory tests)."))
        for field in ("emergency_notification_hours", "authorization_validity_days"):
            if cint(self.get(field)) < 0:
                host.throw(_("{0} cannot be negative.").format(host.label(self.doctype, field)))

    def validate_emails(self):
        for fieldname in ("email", "claims_email", "authorization_email"):
            value = self.get(fieldname)
            if value:
                host.validate_email_address(value, throw=True)

    def validate_percentages(self):
        for fieldname in ("default_coverage_percentage", "discount_percentage"):
            if flt(self.get(fieldname)) < 0 or flt(self.get(fieldname)) > 100:
                host.throw(_("{0} must be between 0 and 100").format(host.label(self.doctype, fieldname)))

    def set_default_copay(self):
        if self.default_coverage_percentage is not None:
            self.default_copay_percentage = 100 - flt(self.default_coverage_percentage)

    def refresh_stats(self):
        stats = get_insurance_company_stats(self.name)
        self.db_set(
            {
                "total_claims_submitted": stats["total_claims"],
                "total_claims_approved": stats["approved"],
                "approval_rate": stats["approval_rate"],
                "total_amount_claimed": stats["total_claimed"],
                "total_amount_approved": stats["total_approved"],
                "average_turnaround_days": stats["avg_turnaround_days"],
                "active_policies": stats["active_policies"],
            }
        )


@host.whitelist()
def get_insurance_company_stats(company):
    """Claims and policy statistics for one insurer."""
    host.has_permission("Healthcare Insurance Company", "read", company, throw=True)

    host.has_permission("Insurance Claim", "read", throw=True)
    host.has_permission("Health Insurance Policy", "read", throw=True)
    claims = host.get_list(
        "Insurance Claim",
        filters={"insurance_company": company, "claim_status": ["not in", ["Draft"]]},
        fields=["claim_status", "total_billed_amount", "total_approved_amount", "submitted_date", "adjudication_date"], limit_page_length=0,
    )
    approved = [c for c in claims if c.claim_status in APPROVED_STATES]
    turnarounds = [
        date_diff(c.adjudication_date, c.submitted_date)
        for c in approved
        if c.submitted_date and c.adjudication_date
    ]
    total = len(claims)
    return {
        "total_claims": total,
        "approved": len(approved),
        "approval_rate": round(len(approved) / total * 100, 1) if total else 0,
        "total_claimed": sum(flt(c.total_billed_amount) for c in claims),
        "total_approved": sum(flt(c.total_approved_amount) for c in approved),
        "avg_turnaround_days": round(sum(turnarounds) / len(turnarounds), 1) if turnarounds else 0,
        "active_policies": len(host.get_list("Health Insurance Policy", filters={"insurance_company": company, "policy_status": "Active", "docstatus": 1}, fields=["name"], limit_page_length=0)),
    }
