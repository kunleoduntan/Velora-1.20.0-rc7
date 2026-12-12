from velora import Document, get_doc, throw
class PipelineSegmentOperationalProfile(Document):
    def validate(self):
        get_doc("Operational Facility", self.operational_facility, ignore_permissions=True)
        length=float(self.length or 0); diameter=float(self.nominal_diameter or 0); design=float(self.design_pressure or 0); maximum=float(self.maximum_operating_pressure or 0)
        if min(length,diameter,design,maximum) < 0: throw("Pipeline dimensions and pressures cannot be negative.")
        if maximum and design and maximum > design: throw("Maximum operating pressure cannot exceed design pressure.")
        if self.operational_status == "Active" and not self.pipeline_type: throw("Active pipeline segments require pipeline type.")
