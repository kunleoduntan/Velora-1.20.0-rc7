from velora import Document, throw
class RegulatoryInspection(Document):
 def validate(self):
  if self.result in ("Findings","Major Findings") and not (self.corrective_action or "").strip(): throw("Inspection findings require corrective action.")
  if self.inspection_status=="Completed" and not self.result: throw("Completed inspection requires result.")
  if self.closure_date and self.action_due_date and self.closure_date>self.action_due_date and self.inspection_status=="Completed": self.inspection_status="Completed"
