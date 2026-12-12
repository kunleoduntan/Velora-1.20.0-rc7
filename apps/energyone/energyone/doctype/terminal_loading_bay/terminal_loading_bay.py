from velora import Document, get_doc, get_list, throw

class TerminalLoadingBay(Document):
    def validate(self):
        facility_rows = get_list("Operational Facility", filters={"name": self.operational_facility}, fields=["name", "facility_type", "disabled"], limit=1, ignore_permissions=True)
        if not facility_rows or facility_rows[0].get("disabled"):
            throw("Select an active Operational Facility.")
        type_rows = get_list("Facility Type", filters={"name": facility_rows[0].get("facility_type")}, fields=["type_name"], limit=1, ignore_permissions=True)
        type_name = (type_rows[0].get("type_name") if type_rows else "") or ""
        if not any(token in type_name.lower() for token in ("terminal", "depot", "tank farm")):
            throw("Loading Bays must belong to a terminal, depot or tank-farm facility.")
        if float(self.nominal_loading_rate or 0) < 0:
            throw("Nominal Loading Rate cannot be negative.")

    def on_update(self):
        profiles = get_list("Terminal Operations Profile", filters={"operational_facility": self.operational_facility}, fields=["name"], limit=1, ignore_permissions=True)
        if profiles:
            profile = get_doc("Terminal Operations Profile", profiles[0]["name"], ignore_permissions=True)
            profile.save(ignore_permissions=True)
