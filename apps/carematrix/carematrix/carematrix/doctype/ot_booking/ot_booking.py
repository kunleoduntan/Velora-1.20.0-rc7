# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import cint, flt, now_datetime

from carematrix.utils.clinical import (
    fill_patient_info,
    notify_practitioner,
    practitioner_name,
    time_plus_minutes,
)


class OTBooking(Document):
    def validate(self):
        fill_patient_info(self)
        self.fetch_theatre_info()
        self.surgeon_name = practitioner_name(self.primary_surgeon)
        self.anesthesiologist_name = practitioner_name(self.anesthesiologist)
        self.calculate_end_time()
        self.validate_booking_times()
        self.check_theatre_conflicts()
        self.calculate_cost()
        self.validate_requirements()
        if not self.booking_status:
            self.booking_status = "Requested"

    def fetch_theatre_info(self):
        if not self.operation_theatre:
            return
        ot = host.db.get_value(
            "Operation Theatre", self.operation_theatre, ["theatre_name", "theatre_type", "status", "is_active"], as_dict=True
        )
        if not ot:
            return
        self.theatre_name, self.theatre_type = ot.theatre_name, ot.theatre_type
        if not ot.is_active:
            host.throw(_("Operation Theatre {0} is not active.").format(self.operation_theatre))
        if self.docstatus == 0 and ot.status in ("Maintenance", "Out of Service"):
            host.throw(_("Operation Theatre {0} is currently {1}.").format(self.operation_theatre, ot.status))

    def calculate_end_time(self):
        if self.scheduled_start_time and cint(self.estimated_duration):
            end, crossed = time_plus_minutes(self.scheduled_start_time, self.estimated_duration)
            if crossed:
                host.throw(_("The estimated duration runs past midnight. Split the booking or shorten the duration."))
            self.scheduled_end_time = end

    def validate_booking_times(self):
        if self.scheduled_start_time and self.scheduled_end_time and str(self.scheduled_end_time) <= str(self.scheduled_start_time):
            host.throw(_("Scheduled end time must be after start time."))

    def check_theatre_conflicts(self):
        if not (self.operation_theatre and self.scheduled_date and self.scheduled_start_time and self.scheduled_end_time):
            return
        _others = host.get_all("OT Booking", filters={"operation_theatre": self.operation_theatre, "scheduled_date": self.scheduled_date, "docstatus": ["!=", 2],
                               "booking_status": ["not in", ["Cancelled", "Rescheduled"]], "name": ["!=", self.name or "new"]},
                               fields=["name", "scheduled_start_time", "scheduled_end_time"])
        conflicts = [(o.name,) for o in _others if str(o.scheduled_start_time) < str(self.scheduled_end_time) and str(o.scheduled_end_time) > str(self.scheduled_start_time)]
        if not conflicts:
            return
        names = ", ".join(r[0] for r in conflicts)
        msg = _("Time conflict in {0} with: {1}.").format(self.operation_theatre, names)
        if self.docstatus == 1 or self.booking_confirmed:
            host.throw(msg)  # a confirmed booking must never overlap another one
        host.msgprint(msg, alert=True, indicator="orange")

    def calculate_cost(self):
        self.total_estimated_cost = round(
            flt(self.surgeon_fee) + flt(self.anesthesia_fee) + flt(self.ot_charge) + flt(self.other_charges), 2
        )

    def validate_requirements(self):
        if self.urgency == "Emergency" and not self.emergency_indication:
            host.throw(_("Emergency indication is required for emergency bookings."))
        if self.blood_requirement and not self.blood_group_required:
            host.throw(_("Specify the blood group required when blood is needed."))

    def on_submit(self):
        self.db_set({"booking_status": "Confirmed", "booking_confirmed": 1, "confirmation_date": now_datetime()})
        notify_practitioner(
            self.primary_surgeon,
            _("OT confirmed: {0} | {1}").format(self.patient_name, self.scheduled_date),
            _("<p>OT booking <b>{0}</b> confirmed for <b>{1}</b><br>Date: {2} | {3} to {4}<br>Theatre: {5} | Procedure: {6}</p>").format(
                self.name, self.patient_name, self.scheduled_date, self.scheduled_start_time, self.scheduled_end_time,
                self.theatre_name or self.operation_theatre, self.planned_procedure or "-",
            ),
        )

    def on_cancel(self):
        self.db_set({"booking_status": "Cancelled", "cancelled": 1})


@host.whitelist()
def get_available_slots(operation_theatre, surgery_date):
    """Bookings already holding a theatre on a date (used to find free slots)."""
    host.has_permission("OT Booking", "read", throw=True)
    return host.get_list(
        "OT Booking",
        filters={
            "operation_theatre": operation_theatre,
            "scheduled_date": surgery_date,
            "docstatus": ["!=", 2],
            "booking_status": ["not in", ["Cancelled", "Rescheduled"]],
        },
        fields=[
            "name", "patient_name", "planned_procedure as surgery_name", "scheduled_start_time", "scheduled_end_time",
            "booking_status as status", "urgency as priority", "surgeon_name",
        ],
        order_by="scheduled_start_time",
    )
