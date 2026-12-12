from velora import Document, get_doc, throw

class TankCalibrationRecord(Document):
    def validate(self):
        if not self.tank:
            throw("Tank is required.")
        tank = get_doc("Tank", self.tank, ignore_permissions=True)
        if tank.disabled:
            throw("Calibration records cannot be created for a disabled Tank.")
        if self.effective_from and self.effective_from < self.calibration_date:
            throw("Effective From cannot be before Calibration Date.")
        if self.next_due_date and self.next_due_date < self.calibration_date:
            throw("Next Calibration Due cannot be before Calibration Date.")
        if self.calibration_status == "Valid" and self.next_due_date and self.next_due_date < __import__("datetime").date.today().isoformat():
            throw("A calibration past its due date cannot be marked Valid.")

    def on_update(self):
        if self.calibration_status == "Valid":
            tank = get_doc("Tank", self.tank, ignore_permissions=True)
            tank.calibration_status = "Current" if not self.next_due_date or self.next_due_date >= __import__("datetime").date.today().isoformat() else "Due"
            tank.last_calibration_date = self.calibration_date
            tank.next_calibration_date = self.next_due_date
            tank.calibration_reference = self.calibration_reference
            tank.save(ignore_permissions=True)
