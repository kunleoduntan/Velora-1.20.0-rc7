from velora import Document, throw

class OilGasSector(Document):
    def validate(self):
        self.sector_code = (self.sector_code or "").strip().upper()
        if not self.sector_code:
            throw("Sector Code is required.")
        if not (self.sector_name or "").strip():
            throw("Sector Name is required.")
