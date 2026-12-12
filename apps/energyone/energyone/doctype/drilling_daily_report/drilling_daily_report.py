from velora import Document, get_doc, throw
class DrillingDailyReport(Document):
    def validate(self):
        get_doc("Well Operational Profile", self.well, ignore_permissions=True)
        start=float(self.depth_start or 0); end=float(self.depth_end or 0); op=float(self.hours_operated or 0); down=float(self.hours_down or 0)
        if min(start,end,op,down) < 0: throw("Depth and hours cannot be negative.")
        if end < start: throw("End depth cannot be below start depth.")
        if op+down > 24.0001: throw("Operating and downtime hours cannot exceed 24 per day.")
        self.meters_drilled=end-start
        if down > 0 and not (self.downtime_reason or "").strip(): throw("Downtime hours require a reason.")
        if self.report_status == "Exception" and not (self.remarks or self.safety_observation or "").strip(): throw("Exception drilling reports require explanation.")
