# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt


from carematrix import host
from carematrix.base import CareDocument as Document
from carematrix.host import flt, nowdate, getdate, date_diff, add_days


class HealthcareRegulation(Document):
    def autoname(self):
        from carematrix.host import make_autoname
        self.name = make_autoname("HCR-.YYYY.-.#####")

    def validate(self):
        self.validate_dates()
        self.calculate_compliance_status()
        self.calculate_overall_compliance()
        self.check_overdue_requirements()

    def validate_dates(self):
        if self.effective_date and self.expiry_date:
            if getdate(self.effective_date) >= getdate(self.expiry_date):
                host.throw("Expiry Date must be after Effective Date.")
        if self.last_audit_date and self.next_audit_date:
            if getdate(self.last_audit_date) >= getdate(self.next_audit_date):
                host.throw("Next Audit Date must be after Last Audit Date.")

    def calculate_compliance_status(self):
        today = getdate(nowdate())
        if self.expiry_date:
            days_to_expiry = date_diff(self.expiry_date, today)
            self.days_to_expiry = days_to_expiry
            if days_to_expiry < 0:
                self.regulation_status = "Expired"
                self.is_overdue = 1
            elif days_to_expiry <= 30:
                self.regulation_status = "Expiring Soon"
                self.is_overdue = 0
            else:
                self.is_overdue = 0
        if self.next_audit_date:
            days_to_audit = date_diff(self.next_audit_date, today)
            self.days_to_next_audit = days_to_audit
            if days_to_audit < 0:
                self.audit_overdue = 1
            else:
                self.audit_overdue = 0

    def calculate_overall_compliance(self):
        requirements = self.get("compliance_requirements") or []
        if requirements:
            total = len(requirements)
            compliant = sum(1 for r in requirements if r.compliance_status == "Compliant")
            partial = sum(1 for r in requirements if r.compliance_status == "Partially Compliant")
            non_compliant = sum(1 for r in requirements if r.compliance_status == "Non-Compliant")
            self.total_requirements = total
            self.compliant_count = compliant
            self.partial_count = partial
            self.non_compliant_count = non_compliant
            score = (compliant * 100 + partial * 50) / total
            self.compliance_score = round(score, 1)
            if score >= 90:
                self.compliance_level = "Fully Compliant"
            elif score >= 70:
                self.compliance_level = "Substantially Compliant"
            elif score >= 50:
                self.compliance_level = "Partially Compliant"
            else:
                self.compliance_level = "Non-Compliant"
            for req in requirements:
                if req.due_date and getdate(req.due_date) < getdate(nowdate()):
                    if req.compliance_status not in ["Compliant", "Not Applicable"]:
                        req.is_overdue = 1
                    else:
                        req.is_overdue = 0

    def check_overdue_requirements(self):
        overdue = sum(1 for r in (self.get("compliance_requirements") or []) if r.get("is_overdue"))
        self.overdue_requirements = overdue
        critical = sum(1 for r in (self.get("compliance_requirements") or [])
                       if r.priority == "Critical" and r.compliance_status == "Non-Compliant")
        self.critical_non_compliant = critical
        if critical > 0 or self.compliance_level == "Non-Compliant":
            self.requires_immediate_action = 1
        else:
            self.requires_immediate_action = 0

    def on_submit(self):
        self.db_set("regulation_status", "Active" if not self.is_overdue else "Expired")
        if self.requires_immediate_action:
            host.msgprint(
                f"⚠️ {self.critical_non_compliant} critical non-compliant requirement(s) found. Immediate action required.",
                indicator="red", alert=True
            )

    def on_cancel(self):
        self.db_set("regulation_status", "Cancelled")


@host.whitelist()
def get_compliance_summary(regulatory_body=None):
    host.has_permission("Healthcare Regulation", "read", throw=True)
    filters = {"docstatus": 1}
    if regulatory_body:
        filters["regulatory_body"] = regulatory_body
    regs = host.get_all("Healthcare Regulation",
        filters=filters,
        fields=["name","regulation_name","compliance_level","compliance_score","is_overdue",
                "days_to_expiry","critical_non_compliant","regulatory_body"]
    )
    total = len(regs)
    compliant = sum(1 for r in regs if r.compliance_level == "Fully Compliant")
    expired = sum(1 for r in regs if r.is_overdue)
    critical_issues = sum(r.critical_non_compliant or 0 for r in regs)
    expiring_soon = sum(1 for r in regs if r.days_to_expiry is not None and 0 <= (r.days_to_expiry or 0) <= 30)
    avg_score = round(sum(flt(r.compliance_score) for r in regs) / total, 1) if total else 0
    return {
        "total": total, "compliant": compliant, "expired": expired,
        "critical_issues": critical_issues, "expiring_soon": expiring_soon,
        "avg_score": avg_score, "regulations": regs[:10]
    }
