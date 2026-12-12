from velora import Document, throw
class StationShiftAttendant(Document):
    def validate(self):
        if not self.employee: throw("Employee is required.")
