from velora import Document, get_list, throw
from energyone.services.facility import generate_facility_code, region_code
class Depot(Document):
    def before_insert(self): self.depot_code = generate_facility_code(self.region, "DP", self.depot_code)
    def validate(self):
        self.depot_code=(self.depot_code or "").strip().upper(); self.depot_name=(self.depot_name or "").strip()
        if not self.depot_name or not self.region: throw("Depot Name and Region are required.")
        region_code(self.region)
        rows=get_list("Tank",filters={"depot":self.name,"disabled":0},fields=["capacity"],limit=10000,ignore_permissions=True) if self.name else []
        self.total_storage_capacity=sum(float(r.get("capacity") or 0) for r in rows)
