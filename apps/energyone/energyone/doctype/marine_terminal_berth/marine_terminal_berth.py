from velora import Document, get_doc, throw
class MarineTerminalBerth(Document):
    def validate(self):
        get_doc("Operational Facility", self.operational_facility, ignore_permissions=True)
        for f in ("max_vessel_length","max_draft","loading_rate"):
            if float(getattr(self,f) or 0)<0: throw(f.replace("_"," ").title()+" cannot be negative.")
        if self.marine_meter_point:
            meter=get_doc("Operational Meter Point", self.marine_meter_point, ignore_permissions=True)
            if meter.operational_facility != self.operational_facility: throw("Meter point must belong to the berth facility.")
