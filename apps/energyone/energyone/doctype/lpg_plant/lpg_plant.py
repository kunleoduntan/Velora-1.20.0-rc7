from velora import Document, throw
from energyone.services.facility import generate_facility_code, region_code
class LPGPlant(Document):
    def before_insert(self): self.plant_code = generate_facility_code(self.region, "LPG", self.plant_code)
    def validate(self):
        self.plant_code=(self.plant_code or "").strip().upper(); self.plant_name=(self.plant_name or "").strip()
        if not self.plant_name or not self.region: throw("LPG Plant Name and Region are required.")
        region_code(self.region)
