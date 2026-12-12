from velora import Document, get_list, throw

class TerminalOperationalLog(Document):
    def validate(self):
        facility = get_list("Operational Facility", filters={"name": self.operational_facility}, fields=["name", "disabled"], limit=1, ignore_permissions=True)
        if not facility or facility[0].get("disabled"):
            throw("Select an active Operational Facility.")
        if self.start_time and self.end_time and self.end_time < self.start_time:
            throw("End Time cannot be before Start Time.")
        if self.event_category in ("Loading", "Unloading") and not self.equipment_reference:
            throw("Loading and unloading logs should identify the operational equipment or bay reference.")
