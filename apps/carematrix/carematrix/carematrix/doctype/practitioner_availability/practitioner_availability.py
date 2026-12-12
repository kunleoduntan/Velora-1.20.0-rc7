# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Practitioner Availability: extra working hours, or time when a practitioner cannot be booked (leave, unavailable).

An open window adds bookable time on top of the practitioner's Schedule; an Unavailable / On Leave window removes time. Two open windows for one practitioner cannot overlap."""


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import cint, getdate, nowdate

from carematrix.utils import appointments as appt
from carematrix.utils import scheduling as sch
from carematrix.utils.clinical import practitioner_name


class PractitionerAvailability(Document):
    def validate(self):
        self.practitioner_name = practitioner_name(self.practitioner)
        start, end = sch.to_min(self.from_time), sch.to_min(self.to_time)
        if end <= start:
            host.throw(_("The window must end after it starts."))
        self.total_duration_minutes = end - start
        if self.availability_status in appt.BLOCKING_STATUSES and not (self.block_reason or "").strip():
            host.throw(_("Give the reason this practitioner cannot be booked."))
        if self.availability_status in appt.OPEN_STATUSES or not self.availability_status:
            self.check_overlap(start, end)
        self.count_slots(start, end)

    def check_overlap(self, start, end):
        for other in host.get_all("Practitioner Availability", filters={"practitioner": self.practitioner, "availability_date": self.availability_date, "name": ["!=", self.name or ""], "availability_status": ["in", list(appt.OPEN_STATUSES)]}, fields=["name", "from_time", "to_time"]):
            if sch.overlaps(start, end, sch.to_min(other.from_time), sch.to_min(other.to_time)):
                host.throw(_("This overlaps another availability window ({0}).").format(other.name))

    def count_slots(self, start, end):
        duration = cint(self.appointment_duration) or appt.slot_duration(self.practitioner)
        self.appointment_duration = duration
        blocked = self.availability_status in appt.BLOCKING_STATUSES
        total = (end - start) // duration
        booked = sum(1 for b0, b1 in appt.busy_blocks(self.practitioner, self.availability_date) if sch.overlaps(start, end, b0, b1))
        self.total_slots, self.booked_slots = total, booked
        self.blocked_slots = total if blocked else 0
        self.available_slots = 0 if blocked else max(total - booked, 0)
        if not blocked and self.availability_status != "Emergency Only":
            self.availability_status = "Partially Available" if (booked and self.available_slots) else "Available"


@host.whitelist()
def update_availability_status(availability):
    """Refresh the booked/available counts of a window (after bookings change)."""
    doc = host.get_doc("Practitioner Availability", availability)
    doc.check_permission("write")
    doc.save()
    return {"available_slots": doc.available_slots, "booked_slots": doc.booked_slots, "status": doc.availability_status}


@host.whitelist()
def block_practitioner(practitioner, date, from_time, to_time, reason, status="Unavailable"):
    """Take a practitioner out of the diary for a period. Returns the appointments already booked in that period so they can be moved (they are not cancelled automatically)."""
    host.has_permission("Practitioner Availability", "create", throw=True)
    if status not in appt.BLOCKING_STATUSES:
        host.throw(_("Choose Unavailable or On Leave."))
    doc = host.get_doc({"doctype": "Practitioner Availability", "practitioner": practitioner, "availability_date": date, "from_time": from_time, "to_time": to_time, "availability_status": status, "block_reason": reason})
    doc.insert()
    start, end = sch.to_min(from_time), sch.to_min(to_time)
    affected = [r for r in host.get_all("Patient Appointment", filters={"practitioner": practitioner, "appointment_date": date, "status": ["in", ["Scheduled", "Confirmed"]]}, fields=["name", "patient_name", "appointment_time", "duration"])
        if sch.overlaps(start, end, sch.to_min(r.appointment_time), sch.to_min(r.appointment_time) + cint(r.duration or 15))]
    if affected:
        host.publish_realtime("carematrix_appointments_affected", {"practitioner": practitioner, "date": str(date), "count": len(affected)})
    return {"availability": doc.name, "appointments_to_move": affected}
