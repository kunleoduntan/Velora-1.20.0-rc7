from velora import Document, get_doc, throw
class HSEHazardRegister(Document):
    def validate(self):
        get_doc("Operational Facility", self.operational_facility, ignore_permissions=True)
        if self.status in ("Controlled", "Closed") and not (self.controls or self.additional_controls or "").strip():
            throw("Controlled or closed hazards require control measures to be documented.")
        if self.status == "Closed" and not self.residual_risk:
            throw("Residual risk is required before closing a hazard.")
