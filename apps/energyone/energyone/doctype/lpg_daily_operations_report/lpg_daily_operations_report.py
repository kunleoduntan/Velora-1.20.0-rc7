from velora import Document, get_doc, throw
class LPGDailyOperationsReport(Document):
 def validate(self):
  plant=get_doc("LPG Operational Plant Profile",self.lpg_plant,ignore_permissions=True)
  if plant.operational_facility!=self.operational_facility: throw("LPG plant must belong to selected facility.")
  nums=[float(self.operating_hours or 0),float(self.downtime_hours or 0),float(self.feed_volume or 0),float(self.lpg_produced_volume or 0),float(self.flared_volume or 0)]
  if min(nums)<0: throw("LPG operational hours and volumes cannot be negative.")
  if nums[0]+nums[1]>24.0001: throw("Operating and downtime hours cannot exceed 24.")
  if nums[1] and not (self.downtime_reason or "").strip(): throw("Downtime requires a reason.")
  if self.operational_status=="Exception" and not (self.remarks or self.downtime_reason or "").strip(): throw("Exception requires explanation.")
