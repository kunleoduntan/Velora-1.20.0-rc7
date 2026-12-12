# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Practitioner Specialization: the specialty master (with a parent specialty for sub-specialties)."""


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
class PractitionerSpecialization(Document):
    def validate(self):
        self.specialization_code = (self.specialization_code or "").upper().strip() or None
        if self.specialization_code and host.db.exists("Practitioner Specialization", {"specialization_code": self.specialization_code, "name": ["!=", self.name or ""]}):
            host.throw(_("Specialty code {0} is already used.").format(self.specialization_code))
        self.is_surgical = 1 if self.category == "Surgical" else 0
        self.specialty_area = self.specialty_area or self.category
        self.check_parent()

    def check_parent(self):
        seen, parent = {self.name}, self.parent_specialty
        while parent:
            if parent in seen:
                host.throw(_("A specialty cannot be its own ancestor."))
            seen.add(parent)
            parent = host.db.get_value("Practitioner Specialization", parent, "parent_specialty")


@host.whitelist()
def get_sub_specialties(specialization):
    host.has_permission("Practitioner Specialization", "read", throw=True)
    return host.get_all("Practitioner Specialization", filters={"parent_specialty": specialization, "is_active": 1}, fields=["name", "specialization_code"], order_by="display_order, name")
