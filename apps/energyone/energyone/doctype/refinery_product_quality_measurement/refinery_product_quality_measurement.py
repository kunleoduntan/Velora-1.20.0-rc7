from velora import Document, get_doc, throw
class RefineryProductQualityMeasurement(Document):
    def validate(self):
        unit=get_doc("Refinery Process Unit", self.refinery_process_unit, ignore_permissions=True)
        if unit.operational_facility != self.operational_facility: throw("Process unit must belong to the selected operational facility.")
        val=float(self.measured_value or 0)
        if self.specification_min is not None and self.specification_max is not None and float(self.specification_min)>float(self.specification_max): throw("Specification minimum cannot exceed maximum.")
        out=(self.specification_min is not None and val<float(self.specification_min)) or (self.specification_max is not None and val>float(self.specification_max))
        if out and self.result!="Out of Specification": throw("Measurement outside specification must be marked Out of Specification.")
        if self.result=="Out of Specification" and not (self.exception_reason or "").strip(): throw("Out-of-specification measurements require an exception reason.")
        if self.result=="Within Specification" and out: throw("Measurement is outside the configured specification range.")
