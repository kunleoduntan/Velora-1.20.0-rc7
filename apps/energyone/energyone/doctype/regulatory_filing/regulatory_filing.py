from velora import Document, throw
class RegulatoryFiling(Document):
 def validate(self):
  if self.period_start and self.period_end and self.period_end<self.period_start: throw("Filing period end cannot precede start.")
  if self.submitted_date and self.due_date and self.submitted_date>self.due_date and self.filing_status in ("Submitted","Acknowledged"): self.submitted_late=1
  if self.filing_status=="Acknowledged" and not (self.acknowledgement_reference or "").strip(): throw("Acknowledged filing requires reference.")
  if self.filing_status in ("Submitted","Acknowledged") and not self.submitted_date: throw("Submitted filing requires submitted date.")
