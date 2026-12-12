# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import make_autoname
from carematrix.host import cint

from carematrix.utils import beds


class Bed(Document):
    def before_naming(self):
        if not self.bed_id:
            self.bed_id = make_autoname("BED-.####")

    def validate(self):
        self.set_full_bed_number()
        self.sync_derived_flags()
        self.validate_status_change()

    def set_full_bed_number(self):
        if not self.bed_number:
            return
        ward_code = host.db.get_value("Ward", self.ward, "ward_code") if self.ward else None
        self.full_bed_number = f"{ward_code or self.ward or ''}-{self.bed_number}".strip("-")

    def sync_derived_flags(self):
        """occupied / is_available are derived from status, never edited directly."""
        if not self.status:
            self.status = "Available"
        if cint(self.maintenance_required) and self.status == "Available":
            self.status = "Maintenance"
        self.occupied = 1 if self.status == "Occupied" else 0
        self.is_available = 1 if (self.status == "Available" and cint(self.is_active)) else 0

    def validate_status_change(self):
        if self.is_new():
            if self.status == "Occupied":
                host.throw(_("A bed becomes Occupied only when a patient is admitted to it."))
            return
        before = self.get_doc_before_save()
        if not before or before.status == self.status:
            return
        if self.status == "Occupied" and not self.flags.from_bed_service:
            host.throw(_("A bed becomes Occupied only when a patient is admitted to it."))
        if before.status == "Occupied" and not self.flags.from_bed_service:
            host.throw(_("Bed {0} is occupied. Discharge or transfer the patient first.").format(self.name))

    def after_insert(self):
        beds.refresh_ward_stats(self.ward)

    def on_update(self):
        if self.has_value_changed("ward") or self.has_value_changed("status") or self.has_value_changed("is_active"):
            beds.refresh_ward_stats(self.ward)
            before = self.get_doc_before_save()
            if before and before.ward and before.ward != self.ward:
                beds.refresh_ward_stats(before.ward)

    def before_delete(self):
        if self.status == "Occupied":
            host.throw(_("Cannot delete an occupied bed."))
        beds.refresh_ward_stats(self.ward)

    @host.whitelist()
    def set_status(self, new_status):
        """Staff status change (cleaned, reserved, under maintenance...). Occupation happens only through admissions."""
        self.check_permission("write")
        beds.set_manual_status(self.name, new_status)
        return {"status": new_status}


@host.whitelist()
def get_available_beds(ward=None, bed_type=None, isolation_required=0):
    filters = {"status": "Available", "is_active": 1}
    if ward:
        filters["ward"] = ward
    if bed_type:
        filters["bed_type"] = bed_type
    if cint(isolation_required):
        filters["is_isolation"] = 1
    return host.get_list(
        "Bed",
        filters=filters,
        fields=["name", "bed_number", "full_bed_number", "ward", "ward_name", "ward_type", "bed_type", "floor", "is_isolation", "daily_rate"],
        order_by="ward, bed_number",
    )


@host.whitelist()
def get_bed_map(ward=None):
    filters = {"is_active": 1}
    if ward:
        filters["ward"] = ward
    rows = host.get_list(
        "Bed",
        filters=filters,
        fields=[
            "name", "bed_number", "full_bed_number", "ward", "ward_name", "status", "bed_type", "is_isolation",
            "patient as current_patient", "patient_name as current_patient_name", "admission as current_admission", "floor",
        ],
        order_by="ward, bed_number",
    )
    grouped = {}
    for bed in rows:
        grouped.setdefault(bed.ward, {"ward_name": bed.ward_name, "beds": []})["beds"].append(bed)
    return grouped
