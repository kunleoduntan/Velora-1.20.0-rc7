from velora import Document, get_doc, get_list, throw

class MeterReading(Document):
    def validate(self):
        nozzle = get_doc("Nozzle", self.nozzle, ignore_permissions=True)
        pump = get_doc("Pump", nozzle.pump, ignore_permissions=True)
        shift = get_doc("Station Shift", self.station_shift, ignore_permissions=True)
        if pump.fuel_station != shift.fuel_station: throw("Nozzle/Pump must belong to the same station as the Shift.")
        self.fuel_station = shift.fuel_station
        self.pump = nozzle.pump
        if float(self.closing_meter or 0) < float(self.opening_meter or 0): throw("Closing meter cannot be less than opening meter.")
        if float(self.test_volume or 0) < 0: throw("Test volume cannot be negative.")
        volume = float(self.closing_meter or 0) - float(self.opening_meter or 0) - float(self.test_volume or 0)
        if volume < 0: throw("Test volume cannot exceed meter movement.")
        self.volume_dispensed = volume
        if shift.status != "Open": throw("Meter readings can only be recorded against an Open shift.")
        previous = get_list("Meter Reading", filters={"nozzle": self.nozzle, "docstatus": 1}, fields=["closing_meter", "name"], limit=1, order_by="creation desc", ignore_permissions=True)
        duplicates = get_list("Meter Reading", filters={"station_shift": self.station_shift, "nozzle": self.nozzle, "docstatus": 1}, fields=["name"], limit=5, ignore_permissions=True)
        if any(row.get("name") != self.name for row in duplicates): throw("A submitted Meter Reading already exists for this Nozzle and Shift.")
        if previous and previous[0].get("name") != self.name and float(self.opening_meter or 0) != float(previous[0].get("closing_meter") or 0):
            throw("Opening meter must equal the previous submitted closing meter.")
    def before_submit(self):
        if self.closing_meter is None: throw("Closing meter reading is required.")
    def on_submit(self):
        nozzle = get_doc("Nozzle", self.nozzle, ignore_permissions=True)
        nozzle.last_closing_meter = self.closing_meter
        nozzle.save(ignore_permissions=True)
    def on_cancel(self):
        previous = get_list("Meter Reading", filters={"nozzle": self.nozzle, "docstatus": 1}, fields=["closing_meter", "name"], limit=2, order_by="creation desc", ignore_permissions=True)
        previous = [row for row in previous if row.get("name") != self.name]
        nozzle = get_doc("Nozzle", self.nozzle, ignore_permissions=True)
        nozzle.last_closing_meter = float(previous[0].get("closing_meter") or 0) if previous else 0
        nozzle.save(ignore_permissions=True)
