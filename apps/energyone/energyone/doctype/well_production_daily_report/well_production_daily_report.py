from velora import Document, get_doc, throw
class WellProductionDailyReport(Document):
    def validate(self):
        well = get_doc("Well Operational Profile", self.well, ignore_permissions=True)
        vals = [float(self.hours_on or 0), float(self.hours_down or 0), float(self.oil_volume or 0), float(self.gas_volume or 0), float(self.water_volume or 0)]
        if min(vals) < 0: throw("Production hours and volumes cannot be negative.")
        if vals[0] + vals[1] > 24.0001: throw("Production and downtime hours cannot exceed 24 hours per day.")
        if float(self.oil_volume or 0) > 0 and well.well_status not in ("Producing", "Shut-In"):
            throw("Oil production requires a Producing or Shut-In well status.")
        total_fluid = float(self.oil_volume or 0) + float(self.water_volume or 0)
        self.water_cut_percent = (100 * float(self.water_volume or 0) / total_fluid if total_fluid else 0) if self.oil_volume_unit and self.oil_volume_unit == self.water_volume_unit else None
        self.oil_rate = float(self.oil_volume or 0) / float(self.hours_on) if float(self.hours_on or 0) else 0
        if float(self.hours_down or 0) > 0 and not (self.downtime_reason or "").strip():
            throw("Downtime requires a reason.")
