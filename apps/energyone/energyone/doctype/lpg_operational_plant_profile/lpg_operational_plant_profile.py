from velora import Document, throw
class LPGOperationalPlantProfile(Document):
 def validate(self):
  if (self.processing_capacity or 0)<0 or (self.storage_capacity or 0)<0: throw("LPG capacities cannot be negative.")
  if self.operational_status=="Active" and not self.operational_facility: throw("Active LPG plant requires facility.")
  if self.operational_status=="Active" and self.safety_readiness_status!="Verified": throw("Active LPG plant requires verified safety readiness.")
