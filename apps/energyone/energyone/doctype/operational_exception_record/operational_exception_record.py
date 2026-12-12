from velora import Document, throw
class OperationalExceptionRecord(Document):
 def validate(self):
  if self.exception_status in ("Acknowledged","In Progress","Resolved","Closed") and (not self.acknowledged_by_reference or not self.acknowledged_at): throw("Acknowledged exception requires user and timestamp.")
  if self.exception_status in ("Resolved","Closed") and (not self.resolution_at or not (self.resolution_summary or "").strip()): throw("Resolved exception requires resolution time and summary.")
  if self.resolution_at and self.detected_at and self.resolution_at<self.detected_at: throw("Resolution cannot precede detection.")
  if self.due_date and self.detected_at and self.due_date<self.detected_at.date(): throw("Due date cannot precede detection date.")
  if self.severity=="Critical" and self.exception_status=="Open" and not self.owner_reference: throw("Open critical exception requires an owner reference.")

