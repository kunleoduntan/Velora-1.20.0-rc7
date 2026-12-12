# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import cint

from carematrix.utils import beds

# default nurse:patient ratio suggested for a ward type (only used when the field is empty)
RATIO_BY_TYPE = {
    "ICU": "1:2", "NICU": "1:2", "Burns": "1:2", "HDU": "1:3", "Surgical": "1:5", "Medical": "1:6",
    "Pediatric": "1:4", "Maternity": "1:4", "Psychiatric": "1:4", "Oncology": "1:4",
}


class Ward(Document):
    def validate(self):
        self.validate_capacity()
        self.calculate_bed_stats()
        if self.ward_type in RATIO_BY_TYPE and not self.typical_staff_ratio:
            self.typical_staff_ratio = RATIO_BY_TYPE[self.ward_type]

    def validate_capacity(self):
        if cint(self.maximum_capacity) and cint(self.maximum_capacity) < cint(self.total_beds):
            host.throw(_("Maximum capacity cannot be lower than the number of beds."))
        if cint(self.total_beds) and cint(self.isolation_rooms) > cint(self.total_beds):
            host.throw(_("Isolation rooms cannot exceed the number of beds."))

    def calculate_bed_stats(self):
        """Counters always come from the beds themselves."""
        if not self.is_new():
            self.update(beds.ward_stats(self.name))


@host.whitelist()
def get_ward_occupancy_summary():
    return host.get_list(
        "Ward",
        filters={"is_active": 1},
        fields=["name", "ward_name", "ward_type", "total_beds", "available_beds", "occupied_beds", "occupancy_rate"],
        order_by="ward_type, ward_name",
    )


@host.whitelist()
def refresh_ward_stats(ward):
    host.has_permission("Ward", "write", ward, throw=True)
    return beds.refresh_ward_stats(ward)
