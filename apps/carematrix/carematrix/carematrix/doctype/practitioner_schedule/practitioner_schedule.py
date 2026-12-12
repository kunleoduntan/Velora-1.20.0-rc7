# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Practitioner Schedule: a practitioner's working day: which shifts, the slot length, and any exceptions (leave, a conference).

Two active schedules for the same practitioner cannot overlap on a date. The generated slot list is for display; bookings are always checked against the live diary."""


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import cint, getdate

from carematrix.utils import appointments as appt
from carematrix.utils import scheduling as sch
from carematrix.utils.clinical import practitioner_name

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


class PractitionerSchedule(Document):
    def validate(self):
        self.practitioner_name = practitioner_name(self.practitioner)
        self.day_of_week = DAYS[getdate(self.schedule_date).weekday()]
        self.is_active = 1 if self.status == "Active" else 0
        windows = self.shift_windows()
        if not windows:
            host.throw(_("Tick at least one shift and give its times."))
        self.working_days_per_week = len(windows)
        self.check_clash(windows)
        self.check_exceptions()
        self.slot_duration = cint(self.slot_duration) or appt.slot_duration(self.practitioner)
        self.build_slots(windows)

    def shift_windows(self):
        out = []
        for flag, start, end in appt.SHIFTS:
            if cint(self.get(flag)):
                s, e = sch.to_min(self.get(start)), sch.to_min(self.get(end))
                if s is None or e is None or e <= s:
                    host.throw(_("The {0} must end after it starts.").format(flag.replace("_", " ")))
                out.append((s, e))
        merged = sch.merge(out)
        if len(merged) < len(out):
            host.throw(_("The shifts overlap each other."))
        return out

    def check_clash(self, windows):
        if self.status != "Active":
            return
        for other in host.get_all("Practitioner Schedule", filters={"practitioner": self.practitioner, "schedule_date": self.schedule_date, "status": "Active", "name": ["!=", self.name or ""]}, fields=["name", *[f for s in appt.SHIFTS for f in s]]):
            for flag, start, end in appt.SHIFTS:
                if cint(other.get(flag)) and any(sch.overlaps(w0, w1, sch.to_min(other.get(start)), sch.to_min(other.get(end))) for w0, w1 in windows):
                    host.throw(_("This overlaps the schedule {0} for the same day.").format(other.name))

    def check_exceptions(self):
        for row in self.schedule_exceptions or []:
            if row.from_date and row.to_date and getdate(row.to_date) < getdate(row.from_date):
                host.throw(_("Exception row {0}: the end date is before the start date.").format(row.idx))
            if bool(row.from_time) != bool(row.to_time):
                host.throw(_("Exception row {0}: give both times, or neither for the whole day.").format(row.idx))

    def build_slots(self, windows):
        slots = sch.make_slots(windows, self.slot_duration)
        self.set("appointment_slots", [])
        for s, e in slots:
            self.append("appointment_slots", {"from_time": sch.from_min(s), "to_time": sch.from_min(e), "duration": self.slot_duration, "status": "Available"})
        self.weekly_total_slots = len(slots)
        if cint(self.max_appointments) and cint(self.max_appointments) < len(slots):
            host.msgprint(_("The schedule allows {0} appointments but has room for {1} slots.").format(self.max_appointments, len(slots)), alert=True, indicator="blue")
