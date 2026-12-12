from velora import Document, get_doc, throw

class TankOperationalMeasurement(Document):
    def validate(self):
        tank = get_doc("Tank", self.tank, ignore_permissions=True)
        capacity = float(tank.capacity or 0)
        observed = float(self.observed_volume or 0)
        corrected = float(self.corrected_volume if self.corrected_volume is not None else observed)
        water = float(self.water_level or 0)
        usable = float(self.usable_volume if self.usable_volume is not None else corrected)
        if min(observed, corrected, water, usable) < 0:
            throw("Measurement volumes and water level cannot be negative.")
        if observed > capacity or corrected > capacity or usable > capacity:
            throw("Measurement volume cannot exceed tank capacity.")
        if usable > corrected:
            throw("Usable volume cannot exceed corrected volume.")
        if self.corrected_volume is not None and corrected != observed and not (self.correction_method and self.correction_reference):
            throw("A corrected volume different from observed volume requires correction method and reference.")
        if water > float(self.dip_height or 0) and self.dip_height is not None:
            throw("Water-bottom level cannot exceed the measured liquid level.")
        if self.measurement_status == "Exception" and not (self.exception_reason or "").strip():
            throw("Exception measurements require an explanation.")
        if self.measurement_status == "Estimated" and not (self.remarks or "").strip():
            throw("Estimated measurements require remarks.")
        self.corrected_volume = corrected
        self.usable_volume = usable

    def before_submit(self):
        if self.measurement_status == "Normal" and not self.measurement_method:
            throw("Measurement method is required before submission.")
