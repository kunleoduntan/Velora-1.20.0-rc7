from velora import Document, get_doc, throw
class TelemetryMeasurementRecord(Document):
 def validate(self):
  point=get_doc("Telemetry Data Point",self.data_point,ignore_permissions=True)
  device=get_doc("Telemetry Device",self.device,ignore_permissions=True)
  if point.device!=self.device: throw("Measurement device must match configured data point device.")
  if not device.operational_facility: throw("Telemetry measurement device must belong to operational facility.")
  if device.status!="Active": throw("Telemetry measurement cannot be recorded for inactive device.")
  if point.enabled!=1: throw("Disabled telemetry data point cannot receive measurements.")
  if self.quality_status=="Good":
   if point.minimum_value is not None and self.measured_value<point.minimum_value: self.out_of_range=1
   if point.maximum_value is not None and self.measured_value>point.maximum_value: self.out_of_range=1
  if self.quality_status in ("Suspect","Bad","Unavailable") and not (self.remarks or self.source_reference or "").strip(): throw("Non-good quality measurement requires source reference or remarks.")
