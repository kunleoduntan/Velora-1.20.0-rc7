from velora import Document, throw
class OperationalMeterPoint(Document):
    def validate(self):
        if self.rollover_value is not None and float(self.rollover_value) <= 0: throw("Meter rollover value must be greater than zero when configured.")
        if self.verification_due_date and self.last_verified_date and self.verification_due_date < self.last_verified_date: throw("Verification due date cannot precede last verified date.")
