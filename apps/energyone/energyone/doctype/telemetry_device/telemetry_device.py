from velora import Document, throw
class TelemetryDevice(Document):
 def validate(self):
  if self.status=="Active" and not self.operational_facility: throw("Active telemetry device requires operational facility.")
  if self.last_seen and self.installation_date and self.last_seen.date()<self.installation_date: throw("Last seen cannot precede installation date.")
