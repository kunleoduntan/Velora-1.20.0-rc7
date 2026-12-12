# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Bed Management = the bed allocation ledger: one entry per period a patient occupies a bed.

The Bed document holds the live state; this ledger holds the history (who, when, how long), which feeds
turnover and length-of-stay statistics. Entries are written by carematrix.utils.beds.
"""


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import get_datetime, now_datetime

from carematrix.utils import beds
from carematrix.utils.clinical import practitioner_name


class BedManagement(Document):
    def validate(self):
        self.validate_dates()
        self.fetch_references()
        self.set_allocation_status()

    def validate_dates(self):
        if self.allocated_datetime and self.released_datetime and get_datetime(self.released_datetime) < get_datetime(self.allocated_datetime):
            host.throw(_("Release time must be after allocation time."))

    def fetch_references(self):
        if self.patient_admission:
            adm = host.db.get_value(
                "Patient Admission", self.patient_admission, ["patient", "attending_physician", "primary_diagnosis"], as_dict=True
            )
            if adm:
                self.patient = self.patient or adm.patient
                self.attending_physician = self.attending_physician or adm.attending_physician
                self.diagnosis = self.diagnosis or adm.primary_diagnosis
        self.attending_physician_name = practitioner_name(self.attending_physician)

    def set_allocation_status(self):
        if self.released_datetime:
            self.allocation_status = "Released"
        elif self.docstatus == 1:
            self.allocation_status = "Active"
        else:
            self.allocation_status = "Pending"

    def on_submit(self):
        """A hand-entered ledger entry occupies the bed. Entries written by the bed service do not repeat that."""
        if self.flags.from_bed_service:
            return
        patient_name = host.db.get_value("Healthcare Patient", self.patient, "patient_name")
        beds.assign_bed(self.bed, self.patient_admission or self.name, self.patient, patient_name, self.attending_physician, self.diagnosis)

    @host.whitelist()
    def release_bed(self, reason=None):
        self.check_permission("write")
        if self.allocation_status != "Active":
            host.throw(_("Only an active allocation can be released."))
        beds.release_bed(self.bed, self.patient_admission or self.name, reason)
        self.reload()
        return {"released": True}


@host.whitelist()
def get_realtime_bed_board():
    """Whole-hospital bed board for the live display."""
    wards = host.get_list(
        "Ward",
        {"is_active": 1},
        fields=["name", "ward_name", "ward_type", "total_beds", "available_beds", "occupied_beds", "occupancy_rate"],
        order_by="ward_type, ward_name",
    )
    for ward in wards:
        ward["beds"] = host.get_list(
            "Bed",
            {"ward": ward.name, "is_active": 1},
            fields=[
                "name", "bed_number", "full_bed_number", "status", "bed_type", "is_isolation",
                "patient_name as current_patient_name", "admission as current_admission", "daily_rate",
            ],
            order_by="bed_number",
        )
    return wards


@host.whitelist()
def get_bed_turnover_stats(from_date=None, to_date=None):
    host.has_permission("Bed Management", "read", throw=True)
    filters = [["docstatus", "=", 1]]
    if from_date:
        filters.append(["allocated_datetime", ">=", from_date])
    if to_date:
        filters.append(["allocated_datetime", "<=", f"{to_date} 23:59:59"])
    rows = host.get_all("Bed Management", filters=filters, fields=["ward", "ward_name", "allocation_status", "allocated_datetime", "released_datetime"])

    def hours(r):
        a, b = host.get_datetime(r.allocated_datetime), host.get_datetime(r.released_datetime)
        return (b - a).total_seconds() / 3600 if a and b else None

    def avg_los(g):
        v = [h for h in (hours(r) for r in g) if h is not None]
        return sum(v) / len(v) if v else None

    out = host.group_rows(rows, lambda r: (r.ward, r.ward_name), key_name="k", total_allocations=len,
                          completed=lambda g: sum(1 for r in g if r.allocation_status == "Released"), avg_los_hours=avg_los)
    for g in out:
        g["ward"], g["ward_name"] = g.pop("k")
    return sorted(out, key=lambda r: r.total_allocations, reverse=True)
