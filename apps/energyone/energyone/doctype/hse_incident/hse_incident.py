from velora import Document, get_doc, throw
class HSEIncident(Document):
    def validate(self):
        get_doc("Operational Facility", self.operational_facility, ignore_permissions=True)
        if self.status == "Closed" and not (self.closure_notes or self.corrective_action or "").strip():
            throw("Closed incidents require closure notes or corrective action.")
        if self.investigation_required and self.status in ("Action Pending", "Closed") and not (self.investigation_findings or self.root_cause or "").strip():
            throw("Investigation findings or root cause are required before action pending or closure.")
        if self.action_due_date and self.incident_date and self.action_due_date < self.incident_date:
            throw("Action due date cannot be before incident date.")
        if self.status == "Closed" and not self.closure_date:
            throw("Closure date is required for a closed incident.")
    def before_submit(self):
        if self.status == "Reported" and self.severity in ("High", "Critical") and not (self.immediate_action or "").strip():
            throw("High and critical incidents require immediate action documentation.")
