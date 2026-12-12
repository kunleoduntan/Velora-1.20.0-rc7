from velora import Document, get_doc, throw
class FleetVehicleInspection(Document):
 def validate(self):
  v=get_doc("Fleet Vehicle Operational Profile",self.vehicle,ignore_permissions=True)
  if self.readiness=="Not Ready": v.operational_status="Out of Service"
  elif self.readiness=="Ready" and v.operational_status=="Out of Service": v.operational_status="Available"
  if self.readiness=="Not Ready" and not (self.defects or self.action_required or "").strip(): throw("Not Ready inspection requires defect or action.")
  if self.next_due_date and self.inspection_date and self.next_due_date<self.inspection_date: throw("Next due date cannot precede inspection.")
  v.save(ignore_permissions=True)
