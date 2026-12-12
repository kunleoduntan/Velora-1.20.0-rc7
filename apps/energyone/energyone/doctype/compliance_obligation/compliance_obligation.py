from velora import Document, throw
class ComplianceObligation(Document):
 def validate(self):
  if self.effective_date and self.due_date and self.due_date<self.effective_date: throw("Due date cannot precede effective date.")
  if self.compliance_status=="Compliant" and not self.completion_date: throw("Compliant obligation requires completion date.")
  if self.compliance_status=="Compliant" and not (self.evidence_reference or "").strip(): throw("Compliant obligation requires evidence reference.")
  if self.completion_date and self.due_date and self.completion_date>self.due_date and self.compliance_status=="Compliant": self.completed_late=1
