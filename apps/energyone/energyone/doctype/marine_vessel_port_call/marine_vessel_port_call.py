from velora import Document, get_doc, throw
class MarineVesselPortCall(Document):
    def validate(self):
        berth=get_doc("Marine Terminal Berth", self.marine_terminal_berth, ignore_permissions=True)
        if berth.operational_facility != self.operational_facility: throw("Berth must belong to selected operational facility.")
        for f in ("arrival_draft","departure_draft"):
            if float(getattr(self,f) or 0)<0: throw(f.replace("_"," ").title()+" cannot be negative.")
        if self.departure_datetime and self.departure_datetime<self.arrival_datetime: throw("Departure must be after arrival.")
        if self.port_call_status in ("Berthed","Operations","Completed") and self.safety_readiness!="Verified": throw("Safety readiness must be verified before berth operations.")
        if berth.max_draft and self.arrival_draft and float(self.arrival_draft)>float(berth.max_draft): throw("Arrival draft exceeds berth maximum draft.")
        if self.port_call_status=="Completed" and not self.departure_datetime: throw("Completed port calls require departure time.")
