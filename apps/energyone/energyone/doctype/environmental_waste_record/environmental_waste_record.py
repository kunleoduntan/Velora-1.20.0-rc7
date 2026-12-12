from velora import Document, throw
class EnvironmentalWasteRecord(Document):
 def validate(self):
  if self.quantity is not None and self.quantity < 0: throw("Waste quantity cannot be negative.")
  if self.disposal_date and self.generated_date and self.disposal_date < self.generated_date: throw("Disposal date cannot precede generation date.")
  if self.handling_status in ("Disposed","Recycled","Treated","Closed") and not (self.disposal_date and (self.disposal_method or self.certificate_reference)): throw("Final waste disposition requires date and method or certificate.")
