# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt


from carematrix import host
from carematrix.base import CareDocument as Document
from carematrix.host import flt, nowdate, getdate, date_diff


class ClinicalAudit(Document):
    def autoname(self):
        from carematrix.host import make_autoname
        self.name = make_autoname("CA-.YYYY.-.#####")

    def validate(self):
        self.validate_dates()
        self.calculate_compliance_scores()
        self.calculate_audit_totals()
        self.determine_audit_grade()
        self.identify_critical_gaps()

    def validate_dates(self):
        if self.audit_start_date and self.audit_end_date:
            if getdate(self.audit_start_date) > getdate(self.audit_end_date):
                host.throw("Audit End Date must be after Start Date.")
        if self.next_audit_date and self.audit_end_date:
            if getdate(self.next_audit_date) <= getdate(self.audit_end_date):
                host.throw("Next Audit Date must be after Audit End Date.")

    def calculate_compliance_scores(self):
        for item in self.get("audit_criteria") or []:
            if item.total_possible and flt(item.total_possible) > 0:
                item.compliance_percentage = round(
                    flt(item.total_achieved) / flt(item.total_possible) * 100, 1
                )
                item.gap = flt(item.total_possible) - flt(item.total_achieved)
                if flt(item.compliance_percentage) < 60:
                    item.status = "Critical Gap"
                elif flt(item.compliance_percentage) < 80:
                    item.status = "Needs Improvement"
                elif flt(item.compliance_percentage) < 95:
                    item.status = "Acceptable"
                else:
                    item.status = "Excellent"
            else:
                item.compliance_percentage = 0
                item.status = "Not Assessed"

    def calculate_audit_totals(self):
        criteria = self.get("audit_criteria") or []
        if criteria:
            total_possible = sum(flt(c.total_possible) for c in criteria)
            total_achieved = sum(flt(c.total_achieved) for c in criteria)
            self.total_criteria = len(criteria)
            self.total_possible_score = total_possible
            self.total_achieved_score = total_achieved
            if total_possible > 0:
                self.overall_compliance_percentage = round(total_achieved / total_possible * 100, 1)
            critical_gaps = sum(1 for c in criteria if c.status == "Critical Gap")
            self.critical_gaps_count = critical_gaps
            self.criteria_met = sum(1 for c in criteria if flt(c.compliance_percentage) >= 80)
        if self.sample_size and flt(self.sample_size) > 0:
            self.sampling_rate = round(flt(self.records_reviewed) / flt(self.sample_size) * 100, 1)

    def determine_audit_grade(self):
        pct = flt(self.overall_compliance_percentage)
        if pct >= 95:
            self.audit_grade = "A — Excellent"
            self.audit_outcome = "Passed"
        elif pct >= 80:
            self.audit_grade = "B — Good"
            self.audit_outcome = "Passed with Recommendations"
        elif pct >= 65:
            self.audit_grade = "C — Satisfactory"
            self.audit_outcome = "Requires Improvement"
        elif pct >= 50:
            self.audit_grade = "D — Unsatisfactory"
            self.audit_outcome = "Failed — Improvement Plan Required"
        else:
            self.audit_grade = "F — Critical"
            self.audit_outcome = "Failed — Immediate Action Required"

    def identify_critical_gaps(self):
        critical = [c.criterion_name for c in (self.get("audit_criteria") or [])
                    if c.status == "Critical Gap"]
        if critical:
            self.critical_findings = "; ".join(critical[:5])

    def on_submit(self):
        self.db_set("audit_status", "Completed")
        if flt(self.overall_compliance_percentage) < 65:
            self.send_low_compliance_alert()

    def send_low_compliance_alert(self):
        try:
            host.sendmail(
                recipients=[(host.users_with_role("System Manager") or [None])[0]],
                subject=f"⚠️ Low Compliance Alert: Clinical Audit {self.name} — {self.overall_compliance_percentage}%",
                message=f"""
                <p>A clinical audit has been completed with <b>low compliance ({self.overall_compliance_percentage}%)</b>.</p>
                <table border="1" cellpadding="6" style="border-collapse:collapse;">
                    <tr><td>Audit</td><td>{self.name}</td></tr>
                    <tr><td>Topic</td><td>{self.audit_topic}</td></tr>
                    <tr><td>Department</td><td>{self.department}</td></tr>
                    <tr><td>Compliance</td><td>{self.overall_compliance_percentage}%</td></tr>
                    <tr><td>Grade</td><td>{self.audit_grade}</td></tr>
                    <tr><td>Critical Gaps</td><td>{self.critical_findings}</td></tr>
                </table>
                """
            )
        except Exception:
            pass

    def on_cancel(self):
        self.db_set("audit_status", "Cancelled")


@host.whitelist()
def get_audit_trends(department=None, audit_type=None):
    host.has_permission("Clinical Audit", "read", throw=True)
    filters = {"docstatus": 1}
    if department:
        filters["department"] = department
    if audit_type:
        filters["audit_type"] = audit_type
    audits = host.get_all("Clinical Audit",
        filters=filters,
        fields=["name","audit_topic","overall_compliance_percentage","audit_grade","audit_outcome","audit_start_date","department"],
        order_by="audit_start_date desc", limit=20
    )
    avg_compliance = round(sum(flt(a.overall_compliance_percentage) for a in audits) / len(audits), 1) if audits else 0
    passed = sum(1 for a in audits if "Passed" in (a.audit_outcome or ""))
    return {
        "total_audits": len(audits), "average_compliance": avg_compliance,
        "passed": passed, "failed": len(audits) - passed,
        "pass_rate": round(passed / len(audits) * 100, 1) if audits else 0,
        "recent": audits[:10]
    }
