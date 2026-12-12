from velora import Document, get_doc, get_list, throw
class TankDip(Document):
    def validate(self):
        if not self.station_shift and not self.reading_date: throw("Specify a Shift or Reading Date.")
        tank = get_doc("Tank", self.tank, ignore_permissions=True)
        if self.station_shift:
            shift = get_doc("Station Shift", self.station_shift, ignore_permissions=True)
            if shift.status != "Open": throw("Tank dips for a shift require the shift to be Open.")
            if tank.fuel_station != shift.fuel_station: throw("Tank must belong to the shift station.")
        if float(self.closing_volume or 0) < 0 or float(self.opening_volume or 0) < 0: throw("Tank volumes cannot be negative.")
        if float(self.opening_volume or 0) > float(tank.capacity or 0): throw("Opening volume exceeds tank capacity.")
        if float(self.closing_volume or 0) > float(tank.capacity or 0): throw("Closing volume exceeds tank capacity.")
        previous = get_list("Tank Dip", filters={"tank": self.tank, "docstatus": 1}, fields=["closing_volume", "name"], limit=1, order_by="creation desc", ignore_permissions=True)
        if self.station_shift:
            duplicates = get_list("Tank Dip", filters={"station_shift": self.station_shift, "tank": self.tank, "docstatus": 1}, fields=["name"], limit=5, ignore_permissions=True)
            if any(row.get("name") != self.name for row in duplicates): throw("A submitted Tank Dip already exists for this Tank and Shift.")
        if previous and previous[0].get("name") != self.name and float(self.opening_volume or 0) != float(previous[0].get("closing_volume") or 0): throw("Opening volume must equal the previous submitted closing volume.")
    def before_submit(self):
        if self.closing_volume is None: throw("Closing volume is required.")
    def on_submit(self):
        tank = get_doc("Tank", self.tank, ignore_permissions=True)
        tank.last_closing_volume = float(self.closing_volume or 0)
        tank.save(ignore_permissions=True)

    def on_cancel(self):
        previous = get_list("Tank Dip", filters={"tank": self.tank, "docstatus": 1}, fields=["closing_volume", "name"], limit=2, order_by="creation desc", ignore_permissions=True)
        previous = [row for row in previous if row.get("name") != self.name]
        tank = get_doc("Tank", self.tank, ignore_permissions=True)
        tank.last_closing_volume = float(previous[0].get("closing_volume") or 0) if previous else 0
        tank.save(ignore_permissions=True)
