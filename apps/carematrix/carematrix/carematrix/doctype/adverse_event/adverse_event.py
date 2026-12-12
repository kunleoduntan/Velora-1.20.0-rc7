# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt


from carematrix import host
from carematrix.base import CareDocument as Document
from carematrix.host import flt, nowdate, now_datetime, getdate, date_diff, add_days


class AdverseEvent(Document):
    def autoname(self):
        from carematrix.host import make_autoname
        self.name = make_autoname("AE-.YYYY.-.MM.-.#####")

    def validate(self):
        self.validate_dates()
        self.set_reporting_defaults()
        self.calculate_severity_score()
        self.check_escalation_required()
        self.validate_investigation()

    def validate_dates(self):
        if self.event_date and self.report_date:
            if getdate(self.event_date) > getdate(self.report_date):
                host.throw("Event Date cannot be after Report Date.")
        if self.event_date and getdate(self.event_date) > getdate(nowdate()):
            host.throw("Event Date cannot be in the future.")
        if self.resolution_date and self.event_date:
            if getdate(self.resolution_date) < getdate(self.event_date):
                host.throw("Resolution Date cannot be before Event Date.")

    def set_reporting_defaults(self):
        if not self.report_date:
            self.report_date = nowdate()
        if not self.reported_by:
            self.reported_by = host.session.user
        if self.event_date and self.report_date:
            self.reporting_delay_days = date_diff(self.report_date, self.event_date)

    def calculate_severity_score(self):
        severity_map = {
            "Mild (Grade 1)": 1, "Moderate (Grade 2)": 2,
            "Severe (Grade 3)": 3, "Life-Threatening (Grade 4)": 4, "Fatal (Grade 5)": 5
        }
        probability_map = {"Definite": 5, "Probable": 4, "Possible": 3, "Unlikely": 2, "Unassessable": 1}
        preventability_map = {
            "Definitely Preventable": 3, "Probably Preventable": 2,
            "Possibly Preventable": 1, "Not Preventable": 0, "Unknown": 0
        }
        sev = severity_map.get(self.severity_grade, 0)
        prob = probability_map.get(self.causality_assessment, 0)
        prev = preventability_map.get(self.preventability, 0)
        self.risk_score = sev * prob
        if self.risk_score >= 15:
            self.risk_level = "Critical"
        elif self.risk_score >= 10:
            self.risk_level = "High"
        elif self.risk_score >= 5:
            self.risk_level = "Medium"
        else:
            self.risk_level = "Low"
        self.is_preventable = 1 if prev >= 2 else 0
        self.preventability_score = prev

    def check_escalation_required(self):
        critical_types = ["Sentinel Event", "Wrong Patient", "Wrong Site Surgery",
                          "Medication Error - Death", "Fall with Serious Injury"]
        if (self.event_category in critical_types or
                self.severity_grade in ["Life-Threatening (Grade 4)", "Fatal (Grade 5)"] or
                self.risk_level == "Critical"):
            self.escalation_required = 1
            if not self.escalation_to:
                self.escalation_to = "Hospital Management"
        else:
            self.escalation_required = 0

    def validate_investigation(self):
        if self.investigation_status == "Completed" and not self.root_cause:
            host.throw("Root Cause is required when investigation is marked Completed.")
        if self.investigation_status == "Completed" and not self.corrective_action:
            host.throw("Corrective Action Plan is required when investigation is Completed.")

    def on_submit(self):
        self.db_set("event_status", "Submitted")
        if self.escalation_required:
            self.send_escalation_notification()

    def send_escalation_notification(self):
        try:
            admin_email = (host.users_with_role("System Manager") or [None])[0]
            if admin_email:
                host.sendmail(
                    recipients=[admin_email],
                    subject=f"[ESCALATION] Adverse Event {self.name} — {self.event_category}",
                    message=f"""
                    <p><b>An adverse event requiring escalation has been reported.</b></p>
                    <table border="1" cellpadding="6" style="border-collapse:collapse;width:100%">
                        <tr><td><b>Event ID</b></td><td>{self.name}</td></tr>
                        <tr><td><b>Patient</b></td><td>{self.patient_name or self.patient}</td></tr>
                        <tr><td><b>Category</b></td><td>{self.event_category}</td></tr>
                        <tr><td><b>Severity</b></td><td>{self.severity_grade}</td></tr>
                        <tr><td><b>Risk Level</b></td><td><b style="color:red">{self.risk_level}</b></td></tr>
                        <tr><td><b>Event Date</b></td><td>{self.event_date}</td></tr>
                        <tr><td><b>Location</b></td><td>{self.event_location or 'Not specified'}</td></tr>
                    </table>
                    """
                )
        except Exception:
            pass

    def on_cancel(self):
        self.db_set("event_status", "Cancelled")


@host.whitelist()
def get_adverse_event_stats(filters=None):
    host.has_permission("Adverse Event", "read", throw=True)
    base = {"docstatus": ["!=", 2]}
    total = host.db.count("Adverse Event", base)
    critical = host.db.count("Adverse Event", {**base, "risk_level": "Critical"})
    sentinel = host.db.count("Adverse Event", {**base, "event_category": "Sentinel Event"})
    preventable = host.db.count("Adverse Event", {**base, "is_preventable": 1})
    open_ev = host.db.count("Adverse Event", {**base, "event_status": ["in", ["Draft", "Submitted", "Under Investigation"]]})
    _rows = host.get_all("Adverse Event", filters=base, fields=["event_category"])
    by_category = sorted(host.group_rows(_rows, "event_category", cnt=len), key=lambda r: r.cnt, reverse=True)[:8]
    _rows = host.get_all("Adverse Event", filters=base, fields=["severity_grade"])
    by_severity = host.group_rows(_rows, "severity_grade", cnt=len)
    return {
        "total": total, "critical": critical, "sentinel": sentinel,
        "preventable": preventable, "open": open_ev,
        "preventable_rate": round(preventable / total * 100, 1) if total else 0,
        "by_category": by_category, "by_severity": by_severity
    }


@host.whitelist()
def get_patient_adverse_events(patient):
    host.has_permission("Adverse Event", "read", throw=True)
    return host.get_all("Adverse Event",
        filters={"patient": patient, "docstatus": ["!=", 2]},
        fields=["name", "event_date", "event_category", "severity_grade", "risk_level", "event_status"],
        order_by="event_date desc"
    )
