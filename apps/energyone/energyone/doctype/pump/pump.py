from velora import Document, throw

class Pump(Document):
    def validate(self):
        self.pump_code = (self.pump_code or "").strip().upper()
        if not self.pump_code or not self.fuel_station:
            throw("Pump Code and Fuel Station are required.")
