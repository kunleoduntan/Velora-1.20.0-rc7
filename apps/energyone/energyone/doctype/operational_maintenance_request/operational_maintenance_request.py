from velora import Document, get_doc, throw
class OperationalMaintenanceRequest(Document):
    def validate(self):
        get_doc("Operational Facility", self.operational_facility, ignore_permissions=True)
        if self.requested_due_date and self.request_date and self.requested_due_date < self.request_date:
            throw("Requested due date cannot be before request date.")
        if self.priority == "Urgent" and not (self.safety_risk or "").strip():
            throw("Urgent maintenance requests require safety risk or isolation details.")
        if self.status == "Rejected" and not (self.review_notes or "").strip():
            throw("Rejected requests require review notes.")
