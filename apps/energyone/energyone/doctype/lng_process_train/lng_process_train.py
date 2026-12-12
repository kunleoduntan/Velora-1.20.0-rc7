from velora import Document, get_doc, throw
class LNGProcessTrain(Document):
    def validate(self):
        get_doc("Operational Facility", self.operational_facility, ignore_permissions=True)
        profile=get_doc("LNG Facility Profile", self.lng_facility_profile, ignore_permissions=True)
        if profile.operational_facility != self.operational_facility: throw("LNG train must belong to its selected operational facility.")
        if float(self.capacity or 0)<0: throw("Train capacity cannot be negative.")
        if self.operational_status=="Active" and float(self.capacity or 0)<=0: throw("Active LNG trains require positive capacity.")
