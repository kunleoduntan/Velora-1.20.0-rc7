from velora import Document, get_doc, throw
class WellOperationalProfile(Document):
    def validate(self):
        get_doc("Operational Facility", self.operational_facility, ignore_permissions=True)
        if self.completion_date and self.spud_date and self.completion_date < self.spud_date:
            throw("Completion date cannot precede spud date.")
        if self.first_production_date and self.completion_date and self.first_production_date < self.completion_date:
            throw("First production date cannot precede completion date.")
        if self.well_status == "Producing" and not self.first_production_date:
            throw("Producing wells require first production date.")
