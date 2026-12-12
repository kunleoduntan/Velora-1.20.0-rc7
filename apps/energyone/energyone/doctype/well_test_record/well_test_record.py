from velora import Document, get_doc, throw
class WellTestRecord(Document):
    def validate(self):
        get_doc("Well Operational Profile", self.well, ignore_permissions=True)
        duration=float(self.test_duration_hours or 0); oil=float(self.oil_volume or 0); gas=float(self.gas_volume or 0); water=float(self.water_volume or 0)
        if duration <= 0 or duration > 24: throw("Test duration must be greater than zero and no more than 24 hours.")
        if min(oil,gas,water) < 0: throw("Test volumes cannot be negative.")
        total=oil+water; self.water_cut_percent=100*water/total if total else 0
        self.oil_rate=oil/duration
        if self.test_end and self.test_start and self.test_end < self.test_start: throw("Test end must be after test start.")
        if self.test_result == "Exception" and not (self.exception_reason or "").strip(): throw("Exception test results require explanation.")
        if self.test_result == "Invalid" and not (self.remarks or self.exception_reason or "").strip(): throw("Invalid tests require remarks or reason.")
