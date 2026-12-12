from velora import Document, get_doc, throw
class GasProcessingDailyReport(Document):
    def validate(self):
        get_doc("Gas Processing Train", self.gas_processing_train, ignore_permissions=True)
        vals=[float(self.operating_hours or 0),float(self.downtime_hours or 0),float(self.gas_inlet_volume or 0),float(self.gas_processed_volume or 0),float(self.gas_flared_volume or 0),float(self.condensate_volume or 0),float(self.lpg_volume or 0)]
        if min(vals)<0: throw("Processing hours and volumes cannot be negative.")
        if vals[0]+vals[1]>24.0001: throw("Operating and downtime hours cannot exceed 24 per day.")
        if float(self.gas_processed_volume or 0)>float(self.gas_inlet_volume or 0): throw("Processed gas volume cannot exceed inlet volume in the same unit basis.")
        if float(self.gas_flared_volume or 0)>float(self.gas_inlet_volume or 0): throw("Flared gas volume cannot exceed inlet volume in the same unit basis.")
        if vals[1]>0 and not (self.downtime_reason or "").strip(): throw("Downtime requires a reason.")
        if self.operating_status=="Exception" and not (self.remarks or self.downtime_reason or "").strip(): throw("Exception reports require explanation.")
