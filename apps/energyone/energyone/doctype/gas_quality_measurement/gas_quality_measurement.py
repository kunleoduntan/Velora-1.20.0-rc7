from velora import Document, get_doc, throw
class GasQualityMeasurement(Document):
    def validate(self):
        get_doc("Operational Facility", self.operational_facility, ignore_permissions=True)
        for field in ("methane_percent","h2s_value","co2_percent","water_content"):
            if getattr(self,field,None) is not None and float(getattr(self,field))<0: throw("Gas quality values cannot be negative.")
        for field in ("methane_percent","co2_percent"):
            value=getattr(self,field,None)
            if value is not None and float(value)>100: throw(f"{field} cannot exceed 100 percent.")
        if self.quality_status in ("Out of Specification","Review Required") and not (self.exception_reason or self.remarks or "").strip(): throw("Out-of-specification or review measurements require explanation.")
        if self.gas_processing_train:
            train=get_doc("Gas Processing Train",self.gas_processing_train,ignore_permissions=True)
            if train.operational_facility != self.operational_facility: throw("Processing train must belong to selected facility.")
