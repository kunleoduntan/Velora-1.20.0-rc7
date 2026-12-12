from velora import Document, get_list, throw

class FacilityType(Document):
    def validate(self):
        self.type_code = (self.type_code or "").strip().upper()
        if not self.type_code:
            throw("Facility Type Code is required.")
        if not self.sector:
            throw("Sector is required.")
        rows = get_list("Oil & Gas Sector", filters={"name": self.sector}, fields=["name", "disabled"], limit=1, ignore_permissions=True)
        if not rows or rows[0].get("disabled"):
            throw("Choose an active Oil & Gas Sector.")
