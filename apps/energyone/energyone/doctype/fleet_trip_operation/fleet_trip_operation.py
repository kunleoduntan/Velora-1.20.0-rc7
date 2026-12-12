from velora import Document, get_doc, throw
class FleetTripOperation(Document):
 def validate(self):
  vehicle=get_doc("Fleet Vehicle Operational Profile",self.vehicle,ignore_permissions=True)
  if vehicle.operational_status in ("Maintenance","Out of Service","Retired"): throw("Vehicle is not available for trip assignment.")
  vals=[float(self.start_odometer or 0),float(self.end_odometer or 0),float(self.distance or 0)]
  if min(vals)<0: throw("Trip odometer and distance cannot be negative.")
  if self.end_odometer and self.start_odometer and self.end_odometer<self.start_odometer: throw("End odometer cannot be below start odometer.")
  if self.start_odometer and self.end_odometer and not self.distance: self.distance=self.end_odometer-self.start_odometer
  if self.arrival_time and self.dispatch_time and self.arrival_time<self.dispatch_time: throw("Arrival must follow dispatch.")
  if self.trip_status=="Completed" and (not self.arrival_time or not self.end_odometer): throw("Completed trip requires arrival time and end odometer.")
  if self.trip_status=="Delayed" and not (self.delay_reason or "").strip(): throw("Delayed trip requires a reason.")
