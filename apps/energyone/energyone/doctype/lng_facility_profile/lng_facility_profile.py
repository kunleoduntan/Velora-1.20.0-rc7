from velora import Document, get_doc, throw
class LNGFacilityProfile(Document):
    def validate(self):
        get_doc("Operational Facility", self.operational_facility, ignore_permissions=True)
        if min(float(self.storage_capacity or 0),float(self.nominal_capacity or 0))<0: throw("Storage and nominal capacity cannot be negative.")
        if self.operational_status=="Active" and float(self.nominal_capacity or 0)<=0: throw("Active LNG facilities require positive nominal capacity.")
