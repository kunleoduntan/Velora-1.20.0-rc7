from velora import Document, get_doc, get_list, throw

class Tank(Document):
    def validate(self):
        legacy = [("Fuel Station", self.fuel_station), ("Depot", self.depot), ("LPG Plant", self.lpg_plant)]
        selected_legacy = [(dt, name) for dt, name in legacy if name]
        if len(selected_legacy) > 1:
            throw("A Tank may belong to only one legacy facility.")
        if not self.operational_facility and len(selected_legacy) != 1:
            throw("A Tank must belong to one Operational Facility or one legacy facility.")
        if self.operational_facility:
            facility_rows = get_list("Operational Facility", filters={"name": self.operational_facility}, fields=["name", "disabled"], limit=1, ignore_permissions=True)
            if not facility_rows or facility_rows[0].get("disabled"):
                throw("Select an active Operational Facility.")
            if selected_legacy:
                legacy_doctype, legacy_name = selected_legacy[0]
                legacy_rows = get_list(legacy_doctype, filters={"name": legacy_name}, fields=["operational_facility"], limit=1, ignore_permissions=True)
                if not legacy_rows or legacy_rows[0].get("operational_facility") != self.operational_facility:
                    throw("The Operational Facility and legacy facility link must refer to the same facility.")
        if not (self.fuel_grade or "").strip():
            throw("Fuel Grade / Operational Type is required.")
        capacity = float(self.capacity or 0)
        if capacity <= 0:
            throw("Tank Capacity must be greater than zero.")
        safe = float(self.safe_fill_level or 0)
        if safe < 0 or safe > capacity:
            throw("Safe Fill Level must be between zero and Capacity.")
        dead = float(self.dead_stock or 0)
        reserve = float(self.operational_reserve or 0)
        if dead < 0 or reserve < 0:
            throw("Dead Stock and Operational Reserve cannot be negative.")
        if dead + reserve >= capacity:
            throw("Dead Stock plus Operational Reserve must be less than Tank Capacity.")
        if self.last_calibration_date and self.next_calibration_date and self.next_calibration_date < self.last_calibration_date:
            throw("Next Calibration Due cannot be before Last Calibration Date.")
        if self.next_calibration_date and self.calibration_status == "Current" and self.next_calibration_date < __import__("datetime").date.today().isoformat():
            throw("Calibration Status cannot be Current when the due date has passed.")

    def on_update(self):
        depots = set()
        if self.depot: depots.add(self.depot)
        old = getattr(self, "_old", None) or {}
        if old.get("depot"): depots.add(old["depot"])
        for depot_name in depots:
            rows = get_list("Tank", filters={"depot": depot_name, "disabled": 0}, fields=["capacity"], limit=10000, ignore_permissions=True)
            depot = get_doc("Depot", depot_name, ignore_permissions=True)
            depot.total_storage_capacity = sum(float(row.get("capacity") or 0) for row in rows)
            depot.save(ignore_permissions=True)
        operational_facilities = set()
        if self.operational_facility: operational_facilities.add(self.operational_facility)
        if old.get("operational_facility"): operational_facilities.add(old["operational_facility"])
        for facility_name in operational_facilities:
            profiles = get_list("Terminal Operations Profile", filters={"operational_facility": facility_name}, fields=["name"], limit=1, ignore_permissions=True)
            if profiles:
                profile = get_doc("Terminal Operations Profile", profiles[0]["name"], ignore_permissions=True)
                profile.save(ignore_permissions=True)
