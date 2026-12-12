from velora import Document, get_list, throw
from datetime import datetime, timezone
from velora.permissions import get_session

class StationShift(Document):
    def validate(self):
        if not self.fuel_station or not self.shift_date or not self.shift_label:
            throw("Fuel Station, Shift Date and Shift are required.")
        if not self.opened_at:
            self.opened_at = datetime.now(timezone.utc)
            self.opened_by = get_session().user
        existing = get_list("Station Shift", filters={"fuel_station": self.fuel_station, "shift_date": self.shift_date, "shift_label": self.shift_label}, fields=["name"], limit=2, ignore_permissions=True)
        if len(existing) > 1 or (existing and existing[0].get("name") != self.name):
            throw("A shift already exists for this station, date and shift label.")
    def before_submit(self):
        if self.status != "Open":
            throw("Only an Open shift can be closed.")
        self.status = "Closed"
        self.closed_by = get_session().user
        self.closed_at = datetime.now(timezone.utc)
