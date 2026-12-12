from velora import Document, throw
class EnvironmentalIncidentRecord(Document):
 def validate(self):
  if self.estimated_quantity is not None and self.estimated_quantity < 0: throw("Estimated quantity cannot be negative.")
  if self.reported_at and self.occurred_at and self.reported_at < self.occurred_at: throw("Reported time cannot precede occurrence.")
  if self.incident_status in ("Resolved","Closed") and not (self.resolution_summary or self.cleanup_action_reference): throw("Resolved incident requires resolution summary or cleanup reference.")
  if self.severity in ("Major","Critical") and not self.regulatory_notification_reference: throw("Major or critical incident requires regulatory notification reference or documented reference.")
