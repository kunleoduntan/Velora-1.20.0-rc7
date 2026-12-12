from velora import Document, get_doc, throw
class LPGFillingOperation(Document):
 def validate(self):
  plant=get_doc("LPG Operational Plant Profile",self.lpg_plant,ignore_permissions=True)
  if plant.operational_facility!=self.operational_facility: throw("LPG plant must belong to selected facility.")
  vals=[float(self.start_measurement or 0),float(self.end_measurement or 0),float(self.measured_quantity or 0)]
  if min(vals)<0: throw("Filling measurements cannot be negative.")
  if self.end_measurement and self.start_measurement and self.end_measurement<self.start_measurement: throw("End measurement cannot be below start measurement.")
  if self.operation_status=="Completed":
   if self.safety_readiness!="Verified": throw("Completed LPG filling requires verified safety readiness.")
   if not self.end_time or not self.measured_quantity: throw("Completed filling requires end time and measured quantity.")
  if self.start_time and self.end_time and self.end_time<self.start_time: throw("End time must follow start time.")
  if self.discrepancy_reason and self.operation_status!="Exception": throw("Discrepancy must be marked Exception.")
