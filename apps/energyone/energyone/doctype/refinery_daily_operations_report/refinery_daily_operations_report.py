from velora import Document, get_doc, throw
class RefineryDailyOperationsReport(Document):
    def validate(self):
        facility=get_doc("Operational Facility", self.operational_facility, ignore_permissions=True)
        unit=get_doc("Refinery Process Unit", self.refinery_process_unit, ignore_permissions=True)
        if unit.operational_facility != self.operational_facility: throw("Process unit must belong to the selected operational facility.")
        values=[float(self.operating_hours or 0),float(self.downtime_hours or 0),float(self.feed_volume or 0),float(self.processed_volume or 0),float(self.flare_volume or 0)]
        if min(values)<0: throw("Hours and volumes cannot be negative.")
        if values[0]+values[1]>24.0001: throw("Operating and downtime hours cannot exceed 24 per day.")
        if values[1]>0 and not (self.downtime_reason or "").strip(): throw("Downtime requires a reason.")
        if values[2]>0 and values[3]>values[2] and self.feed_unit==self.processed_unit: throw("Processed volume cannot exceed feed volume on the same unit basis.")
        if values[4]>values[2] and self.flare_unit==self.feed_unit: throw("Flare volume cannot exceed feed volume on the same unit basis.")
        if self.operational_status=="Exception" and not (self.remarks or self.downtime_reason or "").strip(): throw("Exception reports require an explanation.")
        for row in self.product_yields or []:
            if float(row.volume or 0)<0: throw("Product yield volumes cannot be negative.")
            if row.yield_percent is not None and not 0<=float(row.yield_percent)<=100: throw("Yield percentage must be between 0 and 100.")
