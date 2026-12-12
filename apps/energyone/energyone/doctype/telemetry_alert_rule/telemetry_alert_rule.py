from velora import Document, throw
class TelemetryAlertRule(Document):
 def validate(self):
  if (self.persistence_minutes or 0)<0: throw("Persistence minutes cannot be negative.")
  if self.enabled and not self.severity: throw("Enabled alert rule requires severity.")
