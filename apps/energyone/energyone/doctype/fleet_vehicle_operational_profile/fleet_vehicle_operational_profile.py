from velora import Document, throw
class FleetVehicleOperationalProfile(Document):
 def validate(self):
  if (self.capacity or 0)<0 or (self.odometer or 0)<0: throw("Vehicle capacity and odometer cannot be negative.")
  if self.vehicle_type=="Tank Truck" and (self.capacity or 0)<=0: throw("Tank truck requires positive capacity.")
