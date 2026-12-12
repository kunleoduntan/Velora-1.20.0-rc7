from velora import Document, get_doc, throw
class PipelineOperationalLog(Document):
    def validate(self):
        segment=get_doc("Pipeline Segment Operational Profile", self.pipeline_segment, ignore_permissions=True)
        if segment.operational_facility != self.operational_facility: throw("Pipeline segment must belong to selected facility.")
        values=[float(self.flow_volume or 0),float(self.flow_rate or 0),float(self.inlet_pressure or 0),float(self.outlet_pressure or 0)]
        if min(values)<0: throw("Flow and pressure values cannot be negative.")
        if self.status == "Exception" and not (self.exception_reason or "").strip(): throw("Exception logs require explanation.")
        if self.status == "No Flow" and float(self.flow_volume or 0)>0: throw("No-flow status cannot have positive measured flow volume.")
        if self.status == "Restricted" and not (self.remarks or self.exception_reason or "").strip(): throw("Restricted operation requires remarks or reason.")
