from velora import Document, get_doc, throw
class MarineTransferOperation(Document):
    def validate(self):
        berth=get_doc("Marine Terminal Berth", self.marine_terminal_berth, ignore_permissions=True)
        call=get_doc("Marine Vessel Port Call", self.marine_vessel_port_call, ignore_permissions=True)
        if berth.operational_facility != self.operational_facility or call.operational_facility != self.operational_facility: throw("Berth and port call must belong to selected facility.")
        if call.marine_terminal_berth != self.marine_terminal_berth: throw("Operation berth must match the vessel port call berth.")
        if call.safety_readiness!="Verified": throw("Vessel safety readiness must be verified before transfer operations.")
        if self.end_datetime and self.end_datetime<self.start_datetime: throw("Operation end time must be after start time.")
        for f in ("start_measurement","end_measurement","measured_volume"):
            if float(getattr(self,f) or 0)<0: throw(f.replace("_"," ").title()+" cannot be negative.")
        if self.start_measurement is not None and self.end_measurement is not None and float(self.end_measurement)<float(self.start_measurement): throw("End measurement cannot be less than start measurement.")
        if self.operational_status=="Completed" and (not self.end_datetime or self.measured_volume is None): throw("Completed marine operations require end time and measured volume.")
        if self.operational_status=="Exception" and not (self.discrepancy_reason or self.remarks or "").strip(): throw("Marine operation exceptions require explanation.")
