from velora import Document, get_doc, throw
class FleetTripEvent(Document):
 def validate(self):
  trip=get_doc("Fleet Trip Operation",self.trip,ignore_permissions=True)
  if trip.dispatch_time and self.event_time and self.event_time<trip.dispatch_time: throw("Trip event cannot precede dispatch.")
  if self.follow_up_required and not self.follow_up_due_date: throw("Follow-up required needs due date.")
  if self.event_type in ("Delay","Breakdown","Incident","Route Deviation") and not (self.description or "").strip(): throw("Operational exception requires description.")
