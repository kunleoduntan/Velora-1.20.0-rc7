from velora import Document, get_doc, throw
class RefineryProcessUnit(Document):
    def validate(self):
        get_doc("Operational Facility", self.operational_facility, ignore_permissions=True)
        if float(self.capacity or 0) < 0: throw("Capacity cannot be negative.")
        if self.operational_status == "Active" and float(self.capacity or 0) <= 0: throw("Active refinery units require positive throughput capacity.")
