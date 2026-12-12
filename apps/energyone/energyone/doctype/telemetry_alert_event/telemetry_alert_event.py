from velora import Document, get_doc, throw
class TelemetryAlertEvent(Document):
 def validate(self):
  rule=get_doc("Telemetry Alert Rule",self.alert_rule,ignore_permissions=True)
  if self.event_status in ("Acknowledged","In Progress","Resolved") and (not self.acknowledged_by_reference or not self.acknowledged_time): throw("Acknowledged alert requires user reference and timestamp.")
  if self.event_status=="Resolved" and (not self.resolution_time or not (self.resolution_notes or "").strip()): throw("Resolved alert requires resolution time and notes.")
  if self.resolution_time and self.event_time and self.resolution_time<self.event_time: throw("Resolution cannot precede event time.")
