# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt


from carematrix import host, policy
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import flt, nowdate, getdate, date_diff, add_days, today, get_datetime

class MedicalErrorReport(Document):
    def autoname(self):
        from carematrix.host import make_autoname
        self.name = make_autoname("MER-.YYYY.-.MM.-.#####")

    def validate(self):
        self.validate_dates()
        self.set_defaults()
        self.calculate_harm_score()
        self.classify_error()
        self.check_mandatory_reporting()
        self.validate_regulatory_notification()
        self.set_evidence_upload_details()

    def validate_dates(self):
        if self.error_date and getdate(self.error_date) > getdate(nowdate()):
            host.throw(_("Error Date cannot be in the future."))
        
        if self.error_date and self.report_date:
            if getdate(self.error_date) > getdate(self.report_date):
                host.throw(_("Error Date cannot be after Report Date."))
        
        if self.action_due_date and self.action_due_date < getdate(nowdate()):
            host.msgprint(_("Warning: Action Due Date is in the past."), alert=True, indicator="orange")

    def set_defaults(self):
        if not self.report_date:
            self.report_date = nowdate()
        if not self.reported_by:
            self.reported_by = host.session.user
        if self.error_date and self.report_date:
            self.reporting_delay_hours = date_diff(self.report_date, self.error_date) * 24

    def calculate_harm_score(self):
        # NCC MERP Index with weights
        harm_map = {
            "A — No Error / Near Miss": 0, 
            "B — Error, No Harm": 1,
            "C — Error, Monitoring Required": 2, 
            "D — Error, Intervention Required": 3,
            "E — Temporary Harm, Intervention": 4, 
            "F — Prolonged Hospitalisation": 5,
            "G — Permanent Harm": 7, 
            "H — Near-Death Intervention": 9, 
            "I — Death": 10
        }
        
        self.harm_score = harm_map.get(self.harm_category, 0)
        
        # Enhanced severity classification with sub-categories
        if self.harm_score >= 7:
            self.severity_classification = "Catastrophic"
            self.mandatory_reporting = 1
            self.requires_executive_review = 1
        elif self.harm_score >= 4:
            self.severity_classification = "Major"
            self.mandatory_reporting = 1
            self.requires_executive_review = 1 if self.harm_score >= 6 else 0
        elif self.harm_score >= 2:
            self.severity_classification = "Moderate"
            self.mandatory_reporting = 0
            self.requires_executive_review = 0
        elif self.harm_score >= 1:
            self.severity_classification = "Minor"
            self.mandatory_reporting = 0
            self.requires_executive_review = 0
        else:
            self.severity_classification = "Near Miss"
            self.mandatory_reporting = 0
            self.requires_executive_review = 0

    def classify_error(self):
        medication_types = [
            "Medication — Wrong Drug","Medication — Wrong Dose","Medication — Wrong Route",
            "Medication — Wrong Patient","Medication — Wrong Time","Medication — Omission",
            "Medication — Adverse Drug Reaction"
        ]
        surgical_types = [
            "Surgical — Wrong Site","Surgical — Wrong Procedure","Surgical — Wrong Patient",
            "Surgical — Retained Foreign Body","Surgical — Anaesthesia Error",
            "Surgical — Post-op Complication"
        ]
        diagnostic_types = [
            "Diagnosis — Delayed Diagnosis","Diagnosis — Missed Diagnosis",
            "Diagnosis — Wrong Diagnosis","Diagnosis — Test Error"
        ]
        fall_types = ["Fall — Assisted","Fall — Unassisted","Fall — With Injury"]
        
        if self.error_type in medication_types:
            self.error_class = "Medication Error"
            self.trigger_pharmacy_review()
        elif self.error_type in surgical_types:
            self.error_class = "Surgical Error"
            if "Wrong Site" in self.error_type or "Wrong Patient" in self.error_type or "Wrong Procedure" in self.error_type:
                self.is_never_event = 1
                self.mandatory_reporting = 1
        elif self.error_type in diagnostic_types:
            self.error_class = "Diagnostic Error"
        elif self.error_type in fall_types:
            self.error_class = "Patient Safety Incident"
            if "With Injury" in self.error_type:
                self.injury_occurred = 1
        else:
            t = self.error_type or ""
            self.error_class = ("Treatment Error" if t.startswith("Treatment") and "Equipment" not in t else "Transfusion Error" if t.startswith("Transfusion") or t == "Blood Product Error"
                                else "Infection Control Error" if t.startswith("Infection") else "Documentation Error" if t.startswith("Documentation")
                                else "Communication Error" if t in ("Communication Failure", "Handoff Error") else "Equipment Failure" if "Equipment" in t
                                else "Administrative Error" if t in ("Discharge Error", "Consent Issue", "Privacy Breach", "Supply Shortage") else "Other")

    def trigger_pharmacy_review(self):
        """Auto-assign pharmacy review for medication errors"""
        if self.error_class == "Medication Error" and not self.pharmacy_review_completed:
            pharmacy_users = policy.users_for("notify.pharmacy")
            if pharmacy_users:
                self.pharmacy_reviewer = pharmacy_users[0]
                host.publish_realtime("pharmacy_review_required", 
                    {"docname": self.name, "error_type": self.error_type},
                    user=pharmacy_users[0]
                )

    def check_mandatory_reporting(self):
        never_events = [
            "Surgical — Wrong Site","Surgical — Wrong Patient","Surgical — Wrong Procedure",
            "Surgical — Retained Foreign Body","Transfusion — Wrong Blood Type"
        ]
        reportable_deaths = ["I — Death"]
        
        if self.error_type in never_events:
            self.is_never_event = 1
            self.mandatory_reporting = 1
            self.reporting_deadline = add_days(nowdate(), 15)  # 15-day regulatory deadline
        
        if self.harm_category in reportable_deaths:
            self.mandatory_reporting = 1
            self.reporting_deadline = add_days(nowdate(), 7)  # 7-day death reporting

    def validate_regulatory_notification(self):
        if self.mandatory_reporting and not self.regulatory_notification_date:
            host.msgprint(
                _("⚠️ This error requires mandatory reporting. Please update Regulatory Notification Date."),
                alert=True, indicator="red"
            )
        
        if self.regulatory_notification_date and self.reporting_deadline:
            if getdate(self.regulatory_notification_date) > getdate(self.reporting_deadline):
                host.msgprint(
                    _("⚠️ Regulatory notification was submitted after the deadline!"),
                    alert=True, indicator="orange"
                )
                self.late_reporting = 1

    def set_evidence_upload_details(self):
        """Auto-populate evidence attachment metadata"""
        if self.get("evidence_attachments"):
            for row in self.evidence_attachments:
                if not row.uploaded_by:
                    row.uploaded_by = host.session.user
                if not row.uploaded_date:
                    row.uploaded_date = today()
                if not row.document_name and row.attachment:
                    # Extract filename from attachment URL
                    row.document_name = row.attachment.split("/")[-1]

    def on_submit(self):
        self.db_set("report_status", "Submitted")
        
        # Trigger notifications based on severity
        if self.mandatory_reporting:
            self.send_mandatory_report_alert()
        
        if self.is_never_event:
            self.send_never_event_alert()
            self.create_quality_improvement_task()
        
        if self.requires_executive_review:
            self.notify_executive_committee()

    def create_quality_improvement_task(self):
        """Auto-create QI task for never events"""
        text = _("Quality improvement required. Never event reported: {0}. Error class: {1}. Harm category: {2}. Schedule the root-cause analysis and agree an action plan within 30 days (by {3}).").format(
            self.error_type, self.error_class, self.harm_category, add_days(nowdate(), 30))
        host.assign_task(policy.users_for("notify.quality"), "Medical Error Report", self.name, text, "High")

    def notify_executive_committee(self):
        """Notify hospital leadership of catastrophic/major events"""
        executives = policy.users_for("notify.executive")
        
        if executives:
            host.sendmail(
                recipients=executives,
                subject=f"🚨 EXECUTIVE ALERT: {self.severity_classification} Medical Error - {self.name}",
                message=f"""
                <h3>Executive Summary: Medical Error Report</h3>
                <table border="1" cellpadding="8" style="border-collapse:collapse;">
                    <tr><td><b>Report ID</b></td><td>{self.name}</td></tr>
                    <tr><td><b>Error Type</b></td><td>{self.error_type}</td></tr>
                    <tr><td><b>Severity</b></td><td><b style="color:#dc2626;">{self.severity_classification}</b></td></tr>
                    <tr><td><b>Harm Score</b></td><td>{self.harm_score}/10</td></tr>
                    <tr><td><b>Never Event</b></td><td>{'YES' if self.is_never_event else 'No'}</td></tr>
                    <tr><td><b>Department</b></td><td>{self.department}</td></tr>
                    <tr><td><b>Error Date</b></td><td>{self.error_date}</td></tr>
                    <tr><td><b>Patient</b></td><td>{self.patient_name or 'Anonymous'}</td></tr>
                </table>
                <p><a href="/app/medical-error-report/{self.name}">Click to view full report</a></p>
                """
            )

    def send_mandatory_report_alert(self):
        try:
            # Get regulatory affairs contacts
            recipients = policy.users_for("notify.regulatory")
            
            if not recipients:
                # Fallback to system users
                recipients = host.users_with_role("System Manager")[:5]
            
            if recipients:
                subject = f"{'🚨 NEVER EVENT' if self.is_never_event else '⚠️ Mandatory Report'}: {self.error_type}"
                host.sendmail(
                    recipients=recipients,
                    subject=subject,
                    message=f"""
                    <h3>{'🚨 NEVER EVENT - MANDATORY EXTERNAL REPORTING' if self.is_never_event else '⚠️ MANDATORY REPORTING REQUIRED'}</h3>
                    <p><b>Report ID:</b> {self.name}</p>
                    <p><b>Error Type:</b> {self.error_type}</p>
                    <p><b>Error Class:</b> {self.error_class}</p>
                    <p><b>Harm Category:</b> {self.harm_category}</p>
                    <p><b>Severity:</b> {self.severity_classification}</p>
                    <p><b>Department:</b> {self.department}</p>
                    <p><b>Error Date:</b> {self.error_date}</p>
                    <p><b>Reporting Deadline:</b> {self.reporting_deadline or 'ASAP'}</p>
                    <hr>
                    <p><a href="/app/medical-error-report/{self.name}">🔗 Open Report in CareMatrix</a></p>
                    """
                )
                
                # Log the notification
                self.add_comment(text=f"Mandatory reporting alert sent to {len(recipients)} recipients")
                
        except Exception as e:
            host.log_error(f"Failed to send mandatory report alert: {str(e)}", "Medical Error Report")

    def send_never_event_alert(self):
        """Special alert for never events with executive escalation"""
        try:
            # Get all key stakeholders
            executives = policy.users_for("notify.executive")
            
            if executives:
                host.sendmail(
                    recipients=executives,
                    subject=f"🚨🚨 NEVER EVENT REPORTED: {self.name} - {self.error_type}",
                    message=f"""
                    <h2 style="color:#7c2d12;text-align:center;">🚨 NEVER EVENT - IMMEDIATE ATTENTION REQUIRED</h2>
                    <div style="background:#fee2e2;border:2px solid #dc2626;border-radius:10px;padding:20px;">
                        <p><b>Report ID:</b> {self.name}</p>
                        <p><b>Error Type:</b> <span style="color:#dc2626;font-weight:700;">{self.error_type}</span></p>
                        <p><b>Error Class:</b> {self.error_class}</p>
                        <p><b>Harm Category:</b> {self.harm_category}</p>
                        <p><b>Harm Score:</b> {self.harm_score}/10</p>
                        <p><b>Department:</b> {self.department}</p>
                        <p><b>Error Date:</b> {self.error_date}</p>
                        <p><b>Reported By:</b> {self.reported_by}</p>
                        <p><b>Reporting Deadline:</b> <span style="color:#dc2626;font-weight:700;">{self.reporting_deadline}</span></p>
                    </div>
                    <hr>
                    <h3>Required Actions:</h3>
                    <ol>
                        <li>Immediate root cause analysis within 72 hours</li>
                        <li>Disclosure to patient/family within 24 hours</li>
                        <li>Regulatory notification within required timeframe</li>
                        <li>Executive review within 7 days</li>
                        <li>System-wide safety alert if applicable</li>
                    </ol>
                    <p><a href="/app/medical-error-report/{self.name}" style="background:#7c2d12;color:#fff;padding:10px 20px;text-decoration:none;border-radius:5px;">VIEW COMPLETE REPORT</a></p>
                    """
                )
        except Exception as e:
            host.log_error(f"Failed to send never event alert: {str(e)}", "Medical Error Report")

    def on_update_after_submit(self):
        """Track changes to critical fields after submission"""
        critical_fields = ["root_cause", "corrective_action", "regulatory_notification_date", 
                           "external_reporting_completed", "closure_date"]
        
        for field in critical_fields:
            if self.has_value_changed(field):
                self.add_comment(
                    text=f"Updated {field} from '{(self.get_doc_before_save() or host._dict()).get(field)}' to '{self.get(field)}'"
                )

    def on_cancel(self):
        self.db_set("report_status", "Cancelled")
        self.add_comment(text="Report cancelled")

    def before_rename(self, old_name, new_name, merge=False):
        """Prevent renaming of submitted reports"""
        if self.docstatus == 1:
            host.throw(_("Cannot rename submitted Medical Error Report"))

    def after_rename(self, old_name, new_name, merge):
        """Update dependent records"""
        host.db.set_value("Medical Error Report", new_name, "renamed_from", old_name)


@host.whitelist()
def get_error_analytics(department=None, from_date=None, to_date=None, error_class=None):
    """
    Enhanced analytics with multiple dimensions
    """
    host.has_permission("Medical Error Report", "read", throw=True)
    filters = {"docstatus": 1}
    
    if department:
        filters["department"] = department
    if from_date or to_date:
        filters["error_date"] = host.date_range(from_date, to_date)
    if error_class:
        filters["error_class"] = error_class
    
    errors = host.get_all("Medical Error Report",
        filters=filters,
        fields=["error_type", "error_class", "harm_category", "severity_classification",
                "is_never_event", "mandatory_reporting", "department", "error_date",
                "report_status", "harm_score"]
    )
    
    # Core metrics
    never_events = sum(1 for e in errors if e.is_never_event)
    catastrophic = sum(1 for e in errors if e.severity_classification == "Catastrophic")
    near_misses = sum(1 for e in errors if "Near Miss" in (e.harm_category or ""))
    
    # Classification breakdown
    by_class = {}
    for e in errors:
        cls = e.error_class or "Unknown"
        by_class[cls] = by_class.get(cls, 0) + 1
    
    # Severity distribution
    severity_dist = {}
    for e in errors:
        sev = e.severity_classification or "Unclassified"
        severity_dist[sev] = severity_dist.get(sev, 0) + 1
    
    # Monthly trend
    _f = [["docstatus", "=", 1]] + ([["department", "=", department]] if department else []) + ([["error_date", "between", [from_date, to_date]]] if from_date and to_date else [])
    _rows = host.get_all("Medical Error Report", filters=_f, fields=["error_date", "is_never_event", "harm_score"])
    monthly_trend = sorted(host.group_rows(_rows, lambda r: host.month_of(r.error_date), key_name="month", count=len,
                                           never_events=lambda g: sum(1 for r in g if host.cint(r.is_never_event)), avg_harm_score=lambda g: host.avg(g, "harm_score")),
                           key=lambda r: r.month or "", reverse=True)[:12]
    
    # Department comparison (if no specific department)
    dept_comparison = []
    if not department:
        _f = [["docstatus", "=", 1], ["department", "is", "set"]] + ([["error_date", "between", [from_date, to_date]]] if from_date and to_date else [])
        _rows = host.get_all("Medical Error Report", filters=_f, fields=["department", "is_never_event", "harm_score"])
        dept_comparison = sorted(host.group_rows(_rows, "department", total_errors=len, never_events=lambda g: sum(1 for r in g if host.cint(r.is_never_event)),
                                                 avg_harm_score=lambda g: host.avg(g, "harm_score")), key=lambda r: r.total_errors, reverse=True)[:10]
    
    return {
        "total": len(errors),
        "never_events": never_events,
        "catastrophic": catastrophic,
        "near_misses": near_misses,
        "by_class": [{"class": k, "count": v} for k, v in by_class.items()],
        "severity_distribution": severity_dist,
        "monthly_trend": monthly_trend,
        "department_comparison": dept_comparison,
        "avg_harm_score": sum(e.harm_score or 0 for e in errors) / len(errors) if errors else 0
    }


@host.whitelist()
def assign_pharmacy_review(document_name, reviewer):
    """Assign pharmacy review for medication errors"""
    host.has_permission("Medical Error Report", "write", throw=True)
    if not document_name or not reviewer:
        return
    
    host.db.set_value("Medical Error Report", document_name, {
        "pharmacy_reviewer": reviewer,
        "pharmacy_review_assigned": today()
    })
    
    host.publish_realtime("pharmacy_review_assigned", 
        {"docname": document_name, "reviewer": reviewer})


@host.whitelist()
def get_evidence_attachments(document_name):
    """Get all evidence attachments with metadata"""
    host.has_permission("Medical Error Report", "read", throw=True)
    if not document_name:
        return []
    
    doc = host.get_doc("Medical Error Report", document_name)
    attachments = []
    
    if doc.evidence_attachments:
        for row in doc.evidence_attachments:
            attachments.append({
                "name": row.name,
                "document_name": row.document_name,
                "document_type": row.document_type,
                "attachment": row.attachment,
                "uploaded_date": row.uploaded_date,
                "uploaded_by": row.uploaded_by,
                "description": row.description,
                "expiry_date": row.expiry_date,
                "is_confidential": row.is_confidential,
                "tags": row.tags
            })
    
    return attachments


def send_regulatory_reminder():
    """Scheduled job to remind about pending regulatory notifications"""
    pending_reports = host.db.get_all("Medical Error Report",
        filters={
            "mandatory_reporting": 1,
            "regulatory_notification_date": ["is", "not set"],
            "docstatus": 1,
            "report_status": ["!=", "Closed"]
        },
        fields=["name", "error_type", "reporting_deadline", "department"]
    )
    
    for report in pending_reports:
        host.publish_realtime("regulatory_reminder", report)
    
    return len(pending_reports)
