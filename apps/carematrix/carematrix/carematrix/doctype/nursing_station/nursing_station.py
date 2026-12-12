# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import cint

ACTIVE_STATUSES = ["Admitted", "Under Observation", "Active"]


class NursingStation(Document):
    def validate(self):
        if cint(self.patient_capacity) < 0:
            host.throw(_("Patient capacity cannot be negative."))
        self.calculate_workload()
        if cint(self.patient_capacity) and cint(self.current_patient_count) > cint(self.patient_capacity):
            host.msgprint(
                _("Current patients ({0}) exceed the station's capacity ({1}).").format(self.current_patient_count, self.patient_capacity),
                alert=True,
                indicator="orange",
            )

    def calculate_workload(self):
        if self.is_new() or not self.ward:
            return
        self.current_patient_count = host.db.count(
            "Patient Admission", {"ward": self.ward, "docstatus": 1, "admission_status": ["in", ACTIVE_STATUSES]}
        )
        self.beds_covered = host.db.count("Bed", {"ward": self.ward, "is_active": 1, "nursing_station": ["in", [self.name, ""]]}) or host.db.count(
            "Bed", {"ward": self.ward, "is_active": 1}
        )


@host.whitelist()
def get_station_workload(station):
    host.has_permission("Nursing Station", "read", station, throw=True)
    ward = host.db.get_value("Nursing Station", station, "ward")
    if not ward:
        return {"admissions": [], "ward_count": 0}
    rows = host.get_list(
        "Patient Admission",
        filters={"ward": ward, "docstatus": 1, "admission_status": ["in", ACTIVE_STATUSES]},
        fields=["name", "patient_name", "ward", "bed", "admission_datetime", "primary_diagnosis", "attending_physician_name", "acuity_level"],
    )
    rows.sort(key=lambda r: (r.acuity_level or "9", str(r.admission_datetime or "")))  # "1 - Critical" first
    return {"admissions": rows, "ward_count": 1}
