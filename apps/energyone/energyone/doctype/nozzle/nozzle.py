from velora import Document, get_list, throw

class Nozzle(Document):
    def validate(self):
        self.nozzle_code = (self.nozzle_code or "").strip().upper()
        if not self.pump or not self.tank: throw("Pump and Tank are required.")
        pump_rows = get_list("Pump", filters={"name": self.pump}, fields=["fuel_station", "disabled"], limit=1, ignore_permissions=True)
        if not pump_rows or pump_rows[0].get("disabled"): throw("Selected Pump is unavailable or disabled.")
        station = pump_rows[0].get("fuel_station")
        tank_rows = get_list("Tank", filters={"name": self.tank}, fields=["fuel_station", "depot", "lpg_plant", "disabled"], limit=1, ignore_permissions=True)
        if not tank_rows or tank_rows[0].get("disabled"): throw("Selected Tank is unavailable or disabled.")
        tank_station = tank_rows[0].get("fuel_station")
        if not tank_station: throw("Nozzle Tank must belong to the same Fuel Station as its Pump.")
        if station != tank_station: throw("Selected Tank belongs to a different Fuel Station than the Pump.")
        self.fuel_station = station
