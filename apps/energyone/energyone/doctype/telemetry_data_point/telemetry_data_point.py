from velora import Document, get_doc, throw
class TelemetryDataPoint(Document):
 def validate(self):
  device=get_doc("Telemetry Device",self.device,ignore_permissions=True)
  if not device.operational_facility: throw("Telemetry device must be associated with a facility.")
  if self.minimum_value is not None and self.maximum_value is not None and self.maximum_value<self.minimum_value: throw("Maximum value cannot be below minimum value.")
  if self.normal_minimum is not None and self.normal_maximum is not None and self.normal_maximum<self.normal_minimum: throw("Normal maximum cannot be below normal minimum.")
