from velora import Document, throw
class EmergencyResponsePlan(Document):
 def validate(self):
  if self.review_due_date and self.effective_date and self.review_due_date < self.effective_date: throw("Review due date cannot precede effective date.")
  if self.plan_status == "Active" and not self.response_team: throw("Active emergency plan requires a primary response team.")
  if self.plan_status == "Active" and not self.plan_document_reference: throw("Active emergency plan requires a controlled document reference.")
