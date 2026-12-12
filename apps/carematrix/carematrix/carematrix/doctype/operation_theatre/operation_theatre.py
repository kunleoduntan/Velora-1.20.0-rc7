# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import cint, today

THEATRE_STATUSES = ("Available", "Occupied", "Cleaning", "Maintenance", "Out of Service")

# default turnover (minutes) and laminar-flow need per theatre type (options of Theatre Type)
TYPE_DEFAULTS = {
    "General": (20, 0),
    "Orthopedic": (25, 1),
    "Cardiac": (30, 1),
    "Neuro": (30, 1),
    "Pediatric": (20, 0),
    "Minor OT": (15, 0),
    "Emergency OT": (15, 0),
    "Hybrid OT": (30, 1),
}


class OperationTheatre(Document):
    def validate(self):
        if cint(self.table_count) < 1:
            host.throw(_("An operation theatre must have at least 1 operating table."))
        if cint(self.recovery_beds) < 0:
            host.throw(_("Recovery beds cannot be negative."))
        self.set_type_defaults()
        self.update_utilisation()

    def set_type_defaults(self):
        turnover, laminar = TYPE_DEFAULTS.get(self.theatre_type, (None, None))
        if turnover is not None:
            if not self.min_turnover_minutes:
                self.min_turnover_minutes = turnover
            if self.is_new() and not self.laminar_flow:
                self.laminar_flow = laminar

    def update_utilisation(self):
        if self.is_new():
            return
        base = {"operation_theatre": self.name, "docstatus": 1}
        self.todays_cases = host.db.count(
            "OT Booking",
            {**base, "scheduled_date": today(), "booking_status": ["in", ["Confirmed", "In Progress", "Completed"]]},
        )
        self.cases_in_progress = host.db.count("OT Booking", {**base, "booking_status": "In Progress"})


@host.whitelist()
def get_ot_schedule(operation_theatre, surgery_date):
    host.has_permission("OT Booking", "read", throw=True)
    return host.get_list(
        "OT Booking",
        filters={"operation_theatre": operation_theatre, "scheduled_date": surgery_date, "docstatus": ["!=", 2]},
        fields=[
            "name",
            "patient_name",
            "planned_procedure as surgery_name",
            "scheduled_start_time",
            "scheduled_end_time",
            "surgeon_name",
            "booking_status as status",
            "urgency as priority",
            "estimated_duration as estimated_duration_minutes",
            "anesthesia_type",
        ],
        order_by="scheduled_start_time",
    )


@host.whitelist()
def get_theatre_list():
    return host.get_list(
        "Operation Theatre",
        filters={"is_active": 1},
        fields=["name", "theatre_name", "theatre_type", "table_count", "recovery_beds", "todays_cases", "cases_in_progress", "status"],
        order_by="theatre_type, theatre_name",
    )


@host.whitelist()
def set_theatre_status(theatre, status):
    if status not in THEATRE_STATUSES:
        host.throw(_("Invalid theatre status: {0}").format(status))
    host.has_permission("Operation Theatre", "write", theatre, throw=True)
    host.db.set_value("Operation Theatre", theatre, "status", status)
    return {"status": status}
