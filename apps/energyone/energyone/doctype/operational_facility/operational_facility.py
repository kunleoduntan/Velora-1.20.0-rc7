from velora import Document, get_doc, get_list, throw
from energyone.services.facility import generate_facility_code

class OperationalFacility(Document):
    def validate(self):
        if not self.facility_type:
            throw("Facility Type is required.")
        type_rows = get_list("Facility Type", filters={"name": self.facility_type}, fields=["name", "sector", "type_code", "requires_parent_facility", "disabled"], limit=1, ignore_permissions=True)
        if not type_rows:
            throw("The selected Facility Type does not exist.")
        ft = type_rows[0]
        if ft.get("disabled"):
            throw("The selected Facility Type is disabled.")
        self.sector = ft.get("sector")
        if ft.get("requires_parent_facility") and not self.parent_facility:
            throw("This Facility Type requires a Parent Facility.")
        if self.parent_facility and self.parent_facility == self.name:
            throw("A Facility cannot be its own parent.")
        if self.parent_facility:
            parent = get_doc("Operational Facility", self.parent_facility, ignore_permissions=True)
            if parent.disabled:
                throw("The Parent Facility is disabled.")
            if parent.sector and parent.sector != self.sector:
                throw("Parent and child Facilities must belong to the same Sector.")
            visited = {self.name} if self.name else set()
            current_name = self.parent_facility
            while current_name:
                if current_name in visited:
                    throw("Facility hierarchy cannot contain a cycle.")
                visited.add(current_name)
                current_rows = get_list("Operational Facility", filters={"name": current_name}, fields=["name", "parent_facility"], limit=1, ignore_permissions=True)
                if not current_rows:
                    break
                current_name = current_rows[0].get("parent_facility")
        if self.region:
            rows = get_list("Region", filters={"name": self.region}, fields=["name", "is_group", "disabled"], limit=1, ignore_permissions=True)
            if not rows or rows[0].get("disabled") or rows[0].get("is_group"):
                throw("Choose an active leaf Region.")
        if not self.facility_code and self.region:
            self.facility_code = generate_facility_code(self.region, ft.get("type_code"))
        if self.latitude is not None and self.latitude != "" and not (-90 <= float(self.latitude) <= 90):
            throw("Latitude must be between -90 and 90.")
        if self.longitude is not None and self.longitude != "" and not (-180 <= float(self.longitude) <= 180):
            throw("Longitude must be between -180 and 180.")
        if self.operating_end_date and self.operating_start_date and self.operating_end_date < self.operating_start_date:
            throw("Operating End Date cannot be before Operating Start Date.")

    def before_delete(self):
        children = get_list("Operational Facility", filters={"parent_facility": self.name}, fields=["name"], limit=1, ignore_permissions=True)
        if children:
            throw("A Facility with child Facilities cannot be deleted.")
