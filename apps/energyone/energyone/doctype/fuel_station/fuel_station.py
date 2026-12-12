from velora import Document, throw
from energyone.services.facility import generate_facility_code, region_code
class FuelStation(Document):
    def before_insert(self): self.station_code = generate_facility_code(self.region, "ST", self.station_code)
    def validate(self):
        self.station_code=(self.station_code or "").strip().upper(); self.station_name=(self.station_name or "").strip()
        if not self.station_name or not self.region: throw("Station Name and Region are required.")
        region_code(self.region)
        if self.latitude is not None and not -90 <= float(self.latitude) <= 90: throw("Latitude must be between -90 and 90.")
        if self.longitude is not None and not -180 <= float(self.longitude) <= 180: throw("Longitude must be between -180 and 180.")
