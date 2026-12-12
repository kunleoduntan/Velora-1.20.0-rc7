from velora import Document, get_list, throw

class TerminalOperationsProfile(Document):
    def validate(self):
        facility_rows = get_list("Operational Facility", filters={"name": self.operational_facility}, fields=["name", "facility_type", "sector", "disabled"], limit=1, ignore_permissions=True)
        if not facility_rows or facility_rows[0].get("disabled"):
            throw("Select an active Operational Facility.")
        type_rows = get_list("Facility Type", filters={"name": facility_rows[0].get("facility_type")}, fields=["type_name", "sector"], limit=1, ignore_permissions=True)
        type_name = (type_rows[0].get("type_name") if type_rows else "") or ""
        if not any(token in type_name.lower() for token in ("terminal", "depot", "tank farm")):
            throw("Terminal Operations Profile can only be used for a terminal, depot or tank-farm facility.")
        if float(self.nominal_throughput_capacity or 0) < 0:
            throw("Nominal Throughput Capacity cannot be negative.")
        tanks = get_list("Tank", filters={"operational_facility": self.operational_facility, "disabled": 0}, fields=["capacity", "tank_status"], limit=10000, ignore_permissions=True)
        active_tanks = [row for row in tanks if (row.get("tank_status") or "Active") == "Active"]
        bays = get_list("Terminal Loading Bay", filters={"operational_facility": self.operational_facility, "operational_status": "Active"}, fields=["name"], limit=10000, ignore_permissions=True)
        self.active_tank_count = len(active_tanks)
        self.operational_storage_capacity = sum(float(row.get("capacity") or 0) for row in active_tanks)
        self.loading_bay_count = len(bays)
