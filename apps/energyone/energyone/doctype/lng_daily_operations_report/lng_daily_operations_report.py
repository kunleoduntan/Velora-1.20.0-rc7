from velora import Document, get_doc, throw
class LNGDailyOperationsReport(Document):
    def validate(self):
        unit=get_doc("LNG Process Train", self.lng_process_train, ignore_permissions=True)
        if unit.operational_facility != self.operational_facility: throw("LNG train must belong to the selected operational facility.")
        vals=[float(self.operating_hours or 0),float(self.downtime_hours or 0),float(self.feed_gas_volume or 0),float(self.lng_produced_volume or 0),float(self.fuel_gas_volume or 0),float(self.boil_off_volume or 0),float(self.flare_volume or 0)]
        if min(vals)<0: throw("Operating hours and operational volumes cannot be negative.")
        if vals[0]+vals[1]>24.0001: throw("Operating and downtime hours cannot exceed 24 per day.")
        if vals[1]>0 and not (self.downtime_reason or "").strip(): throw("Downtime requires a reason.")
        if self.operational_status=="Exception" and not (self.remarks or self.downtime_reason or "").strip(): throw("Exception reports require an explanation.")
        if self.fuel_gas_unit==self.feed_gas_unit and vals[4]>vals[2]: throw("Fuel gas cannot exceed feed gas on the same unit basis.")
        if self.boil_off_unit==self.feed_gas_unit and vals[5]>vals[2]: throw("Boil-off gas cannot exceed feed gas on the same unit basis.")
        if self.flare_unit==self.feed_gas_unit and vals[6]>vals[2]: throw("Flared gas cannot exceed feed gas on the same unit basis.")
