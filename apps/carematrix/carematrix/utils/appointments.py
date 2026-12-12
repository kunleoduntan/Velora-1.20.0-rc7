"""Appointment availability: the working windows a practitioner has on a date, who already holds a slot, and which slots are free.

Windows come from the practitioner's Schedule for the date (its shifts) plus Availability records (extra hours), less anything blocked (leave, schedule exceptions).
A practitioner with no schedule or availability for a date is not working that day: nothing can be booked without an approved override."""

from carematrix import host
from carematrix.host import cint, getdate, now_datetime, nowdate

from carematrix.utils import scheduling as sch

INACTIVE = ("Cancelled", "No Show")  # appointments that no longer hold a slot
SHIFTS = (("morning_shift", "morning_from_time", "morning_to_time"), ("afternoon_shift", "afternoon_from_time", "afternoon_to_time"), ("evening_shift", "evening_from_time", "evening_to_time"))
OPEN_STATUSES = ("Available", "Partially Available", "Emergency Only")
BLOCKING_STATUSES = ("Unavailable", "On Leave")


def cfg(field, default=None):
    value = host.db.get_single_value("CareMatrix Settings", field)
    return default if value in (None, "") else value


def slot_duration(practitioner, appointment_type=None, schedule_duration=None):
    """Minutes per appointment: the schedule's slot, else the appointment type's, else the practitioner's, else the hospital default."""
    for value in (schedule_duration, host.db.get_value("Appointment Type", appointment_type, "default_duration") if appointment_type else None,
            host.db.get_value("Healthcare Practitioner", practitioner, "consultation_duration"), cfg("default_appointment_duration")):
        if cint(value) > 0:
            return cint(value)
    return 15


def working_windows(practitioner, date):
    """(windows, schedule_slot_duration): the practitioner's bookable windows on a date, as minutes since midnight."""
    date = getdate(date)
    schedules = host.get_all("Practitioner Schedule", filters={"practitioner": practitioner, "schedule_date": date, "status": "Active"},
        fields=["name", "slot_duration", *[f for s in SHIFTS for f in s]])
    windows, blocks, duration = [], [], None
    for sc in schedules:
        duration = duration or sc.slot_duration
        for flag, start, end in SHIFTS:
            if cint(sc.get(flag)) and sc.get(start) and sc.get(end):
                windows.append((sch.to_min(sc.get(start)), sch.to_min(sc.get(end))))
    for av in host.get_all("Practitioner Availability", filters={"practitioner": practitioner, "availability_date": date}, fields=["from_time", "to_time", "availability_status"]):
        span = (sch.to_min(av.from_time), sch.to_min(av.to_time))
        if av.availability_status in BLOCKING_STATUSES:
            blocks.append(span)
        elif av.availability_status in OPEN_STATUSES:
            windows.append(span)
    if schedules:
        for ex in host.get_all("Doctor Schedule Exception", filters={"parent": ["in", [s.name for s in schedules]], "parenttype": "Practitioner Schedule"}, fields=["from_date", "to_date", "from_time", "to_time"]):
            if ex.from_date and ex.to_date and getdate(ex.from_date) <= date <= getdate(ex.to_date):
                blocks.append((sch.to_min(ex.from_time), sch.to_min(ex.to_time)) if (ex.from_time and ex.to_time) else (0, 1440))
    return sch.subtract(windows, blocks), duration


def busy_blocks(practitioner, date, exclude=None, appointment_type=None):
    """Periods already held by this practitioner's live appointments."""
    rows = host.get_all("Patient Appointment", filters={"practitioner": practitioner, "appointment_date": getdate(date), "status": ["not in", list(INACTIVE)], "name": ["!=", exclude or ""]},
        fields=["name", "appointment_time", "duration", "patient"])
    default = slot_duration(practitioner, appointment_type)
    return [(sch.to_min(r.appointment_time), sch.to_min(r.appointment_time) + (cint(r.duration) or default)) for r in rows if r.appointment_time]


def available_slots(practitioner, date, appointment_type=None, exclude=None):
    """Free slots on a date: [{"from": "09:00:00", "to": "09:30:00"}]. Today's past slots, a full day, and a day the practitioner is not working give none."""
    windows, schedule_duration = working_windows(practitioner, date)
    if not windows:
        return []
    cap = cint(host.db.get_value("Healthcare Practitioner", practitioner, "max_appointments_per_day")) or cint(cfg("max_appointments_per_day", 0))
    if cap and len(busy_blocks(practitioner, date, exclude)) >= cap:
        return []
    duration = slot_duration(practitioner, appointment_type, schedule_duration)
    now = now_datetime()
    earliest = (now.hour * 60 + now.minute) if getdate(date) == getdate(nowdate()) else None
    slots = sch.free_slots(sch.make_slots(windows, duration, cint(cfg("appointment_buffer_time", 0))), busy_blocks(practitioner, date, exclude, appointment_type), earliest)
    return [{"from": sch.from_min(s), "to": sch.from_min(e)} for s, e in slots]
