"""Appointment-slot arithmetic as pure functions (no database, no Frappe), so the rules that stop double-booking can be tested exhaustively.

Times are whole minutes since midnight. A window or slot is a (start, end) pair; end is exclusive, so a slot ending at 09:30 and one starting at 09:30 do not overlap.
"""
from datetime import time, timedelta


def to_min(value):
    """'09:30', '09:30:00', datetime.time or timedelta -> minutes since midnight."""
    if value is None or value == "":
        return None
    if isinstance(value, timedelta):
        return int(value.total_seconds() // 60)
    if isinstance(value, time):
        return value.hour * 60 + value.minute
    parts = str(value).split(":")
    return int(parts[0]) * 60 + int(parts[1])


def from_min(minutes):
    return f"{int(minutes) // 60:02d}:{int(minutes) % 60:02d}:00"


def overlaps(a0, a1, b0, b1):
    return a0 < b1 and b0 < a1


def merge(windows):
    """Sort and join windows that touch or overlap."""
    out = []
    for s, e in sorted(w for w in windows if w[1] > w[0]):
        if out and s <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], e))
        else:
            out.append((s, e))
    return out


def subtract(windows, blocks):
    """Windows with the blocked periods cut out."""
    result = merge(windows)
    for b0, b1 in merge(blocks):
        cut = []
        for s, e in result:
            if not overlaps(s, e, b0, b1):
                cut.append((s, e))
                continue
            if s < b0:
                cut.append((s, b0))
            if b1 < e:
                cut.append((b1, e))
        result = cut
    return result


def make_slots(windows, duration, buffer=0):
    """Slots of `duration` minutes inside the windows, `buffer` minutes apart. A partial slot at the end of a window is not offered."""
    duration, step = int(duration), int(duration) + int(buffer or 0)
    if duration <= 0:
        return []
    slots = []
    for s, e in merge(windows):
        t = s
        while t + duration <= e:
            slots.append((t, t + duration))
            t += step
    return slots


def free_slots(slots, busy, earliest=None):
    """Slots that overlap no busy period and do not start before `earliest` (used for today, so past slots are not offered)."""
    return [(s, e) for s, e in slots if (earliest is None or s >= earliest) and not any(overlaps(s, e, b0, b1) for b0, b1 in busy)]


def within(windows, start, end):
    """True if [start, end) lies completely inside one working window."""
    return any(w0 <= start and end <= w1 for w0, w1 in merge(windows))


def conflicts(busy, start, end):
    """The busy periods a proposed appointment would overlap."""
    return [(b0, b1) for b0, b1 in busy if overlaps(start, end, b0, b1)]


def hours_until(appointment_dt, now_dt):
    return (appointment_dt - now_dt).total_seconds() / 3600


def is_late_cancellation(appointment_dt, cancelled_dt, policy_hours):
    """Cancelled with less notice than the policy asks for (a policy of 0 means no such rule)."""
    return bool(policy_hours) and hours_until(appointment_dt, cancelled_dt) < float(policy_hours)


def no_show_allowed(appointment_dt, now_dt, grace_minutes=30):
    """A patient can only be marked a no-show once the appointment time plus the grace period has passed."""
    return now_dt >= appointment_dt + timedelta(minutes=int(grace_minutes or 0))
