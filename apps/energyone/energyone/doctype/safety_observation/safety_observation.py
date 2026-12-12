from velora import Document, get_doc, throw
class SafetyObservation(Document):
    def validate(self):
        get_doc("Operational Facility", self.operational_facility, ignore_permissions=True)
        if self.action_required and not (self.action_owner_reference or "").strip():
            throw("Action-required observations need an action owner reference.")
        if self.action_required and self.action_due_date and self.action_due_date < self.observation_date:
            throw("Action due date cannot be before observation date.")
        if self.status == "Closed" and not self.closure_date:
            throw("Closure date is required when closing an observation.")
        if self.status == "Closed" and not (self.closure_notes or self.action_notes or "").strip():
            throw("Closed observations require closure notes or action notes.")
