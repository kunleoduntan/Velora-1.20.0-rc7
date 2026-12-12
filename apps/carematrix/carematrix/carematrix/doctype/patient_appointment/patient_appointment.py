# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Patient Appointment: a booked time with a practitioner.

  * Double-booking is prevented: booking is serialised per practitioner (the practitioner's record is locked while the check runs), and an appointment must fit inside
    the practitioner's working windows. Booking outside them, or on top of another patient, needs a reason and a doctor's or administrator's approval.
  * A deposit (when the hospital asks for one, for self-paying patients) must be received or waived before the appointment is CONFIRMED; an unconfirmed booking still waiting
    for its deposit is released after the hold time in CareMatrix Settings.
  * Status moves only through the steps below (confirm, check in, no-show, cancel, reschedule); completing it is the visit being closed.
"""
from carematrix import host, policy
from carematrix.host import _
from datetime import datetime, timedelta


from carematrix.base import CareDocument as Document
from carematrix.host import add_days, cint, flt, get_datetime, getdate, now_datetime, nowdate, strip_html

from carematrix.utils import appointments as appt
from carematrix.utils import billing, hmo
from carematrix.utils import billing_math as bm
from carematrix.utils import scheduling as sch
from carematrix.utils.clinical import age_string, practitioner_name

LIVE = ("Scheduled", "Confirmed", "Checked In", "In Progress")
DEPOSIT_OK = ("Not Required", "Paid", "Waived", "")


class PatientAppointment(Document):
    def validate(self):
        self.fill_patient()
        self.fill_practitioner_and_type()
        self.status = self.status or "Scheduled"
        moved = self.is_new() or any(self.has_value_changed(f) for f in ("appointment_date", "appointment_time", "practitioner", "duration"))
        if self.status == "Scheduled" and moved:  # only a booking being made or moved is checked; editing a note on an existing one is not re-judged
            self.check_booking_rules()
        self.check_deposit()

    # ---- who and what ---------------------------------------------------------------------------------------
    def fill_patient(self):
        p = host.db.get_value("Healthcare Patient", self.patient, ["patient_name", "date_of_birth", "gender", "mobile", "email", "deceased"], as_dict=True)
        if not p:
            return
        if cint(p.deceased):
            host.throw(_("{0} is recorded as deceased and cannot be given an appointment.").format(p.patient_name))
        self.update({"patient_name": p.patient_name, "patient_age": age_string(p.date_of_birth), "patient_gender": p.gender, "patient_mobile": p.mobile, "patient_email": p.email})
        policy = billing.active_policy(self.patient, self.appointment_date) if self.appointment_date else None
        self.insurance_provider, self.insurance_policy_number = (policy["insurance_company"], policy["policy_number"]) if policy else (None, None)

    def fill_practitioner_and_type(self):
        pr = host.db.get_value("Healthcare Practitioner", self.practitioner, ["full_name", "department", "consultation_fee", "status", "accepting_new_patients"], as_dict=True)
        if not pr:
            host.throw(_("Choose the practitioner."))
        if pr.status and pr.status != "Active":
            host.throw(_("{0} is {1} and cannot be booked.").format(pr.full_name, pr.status))
        if self.appointment_type == "New Patient" and pr.accepting_new_patients is not None and not cint(pr.accepting_new_patients) and self.is_new():
            host.throw(_("{0} is not accepting new patients.").format(pr.full_name))
        self.practitioner_name = pr.full_name or practitioner_name(self.practitioner)
        self.department = self.department or pr.department
        self.duration = cint(self.duration) or appt.slot_duration(self.practitioner, self.appointment_type)
        if self.appointment_time:
            start = sch.to_min(self.appointment_time)
            if start + self.duration > 1440:
                host.throw(_("The appointment would run past midnight."))
            self.end_time = sch.from_min(start + self.duration)
        fee = host.db.get_value("Appointment Type", self.appointment_type, "default_fee") if self.appointment_type and host.db.exists("Appointment Type", self.appointment_type) else None
        self.appointment_fee = flt(fee) or flt(pr.consultation_fee)

    # ---- booking rules --------------------------------------------------------------------------------------
    def violations(self):
        """Everything wrong with the requested time, as a list of messages (empty if it can be booked normally)."""
        out = []
        start = sch.to_min(self.appointment_time)
        end = start + cint(self.duration)
        windows, _dur = appt.working_windows(self.practitioner, self.appointment_date)
        if not windows:
            out.append(_("{0} has no schedule on {1}.").format(self.practitioner_name, self.appointment_date))
        elif not sch.within(windows, start, end):
            out.append(_("{0} is not working at that time (working: {1}).").format(self.practitioner_name, ", ".join(f"{sch.from_min(a)[:5]}-{sch.from_min(b)[:5]}" for a, b in windows)))
        busy = appt.busy_blocks(self.practitioner, self.appointment_date, exclude=self.name, appointment_type=self.appointment_type)
        if sch.conflicts(busy, start, end) and not cint(appt.cfg("allow_overlap_appointments", 0)):
            out.append(_("{0} already has an appointment at that time.").format(self.practitioner_name))
        cap = cint(host.db.get_value("Healthcare Practitioner", self.practitioner, "max_appointments_per_day")) or cint(appt.cfg("max_appointments_per_day", 0))
        if cap and len(busy) >= cap:
            out.append(_("{0} already has the maximum of {1} appointments that day.").format(self.practitioner_name, cap))
        return out

    def check_booking_rules(self):
        if not cint(appt.cfg("allow_appointment_booking", 1)):
            host.throw(_("Appointment booking is switched off."))
        if not (self.appointment_date and self.appointment_time):
            return
        when = get_datetime(f"{self.appointment_date} {self.appointment_time}")
        if self.is_new() and when < now_datetime() - timedelta(minutes=5):
            host.throw(_("That time has already passed."))
        limit = cint(appt.cfg("advance_booking_days", 0))
        if limit and getdate(self.appointment_date) > getdate(add_days(nowdate(), limit)):
            host.throw(_("Appointments can be booked at most {0} days ahead.").format(limit))
        host.db.get_value("Healthcare Practitioner", self.practitioner, "name", for_update=True)  # one booking at a time per practitioner, so two receptionists cannot take the same slot
        problems = self.violations()
        if True:
            same = host.db.get_value("Patient Appointment", {"patient": self.patient, "appointment_date": self.appointment_date, "appointment_time": self.appointment_time, "status": ["not in", list(appt.INACTIVE)], "name": ["!=", self.name or ""]}, "name")
            if same:
                host.throw(_("This patient already has an appointment at that time ({0}).").format(same))
        if problems and not cint(self.overbooked):
            host.throw("<br>".join(problems) + "<br>" + _("To book anyway, tick 'Overbooked', give the reason and have a doctor or administrator approve it."), title=_("Cannot book"))
        if problems:
            if not strip_html(self.override_reason or "").strip():
                host.throw(_("Give the reason for booking outside the schedule."))
            if not self.override_approved_by or not policy.can("appointment.overbook", self.override_approved_by):
                host.throw(_("A doctor or administrator must approve booking outside the schedule."))
            if self.override_approved_by in (self.owner, host.session.user) and not policy.is_system_manager():
                host.throw(_("The approval must come from someone other than the person booking."))
        else:
            self.overbooked = 0
        limit_n = cint(appt.cfg("repeat_no_show_warning", 3))
        if self.is_new() and limit_n and host.db.count("Patient Appointment", {"patient": self.patient, "status": "No Show", "appointment_date": [">=", add_days(nowdate(), -180)]}) >= limit_n:
            host.msgprint(_("This patient has missed {0} or more appointments in the last 6 months. Consider asking for a deposit.").format(limit_n), alert=True, indicator="orange")

    # ---- deposit ----------------------------------------------------------------------------------------------
    def check_deposit(self):
        required = billing.appointment_deposit_required(self.patient, self.appointment_date) if self.appointment_date else 0.0
        paid = billing.deposits_received(appointment=self.name) if (self.name and not self.is_new()) else 0.0
        self.deposit_required, self.deposit_paid = required, paid
        if cint(self.deposit_waived):
            if not strip_html(self.deposit_waiver_reason or "").strip():
                host.throw(_("Give the reason for waiving the deposit."))
            if not self.deposit_waiver_approved_by or not policy.can("deposit.waive", self.deposit_waiver_approved_by):
                host.throw(_("A waived deposit needs approval from billing or an administrator."))
            if self.deposit_waiver_approved_by in (self.owner, host.session.user) and not policy.is_system_manager():
                host.throw(_("The waiver must be approved by someone other than the person booking."))
        self.deposit_status = bm.deposit_status(required, paid, cint(self.deposit_waived))

    # ---- steps ---------------------------------------------------------------------------------------------------
    def _only(self, *states):
        if self.status not in states:
            host.throw(_("This appointment is {0}; that is only possible when it is {1}.").format(self.status, " or ".join(states)))

    @host.whitelist()
    def confirm(self):
        self.check_permission("write")
        self._only("Scheduled")
        problem = hmo.verification_problem(self.patient, nowdate())
        if problem:
            host.msgprint(problem + " " + _("Verify the enrollee before the visit is billed."), indicator="orange", alert=True)
        self.check_deposit()
        if self.deposit_status not in DEPOSIT_OK:
            host.throw(_("A deposit of {0} is needed to confirm this appointment ({1} received).").format(self.deposit_required, self.deposit_paid), title=_("Deposit"))
        self.db_set({"status": "Confirmed", "confirmed": 1, "confirmation_date": nowdate(), "confirmed_by": host.session.user, "deposit_status": self.deposit_status})
        return {"status": "Confirmed"}

    @host.whitelist()
    def check_in(self):
        """The patient has arrived. Gets the next queue number for that practitioner today."""
        self.check_permission("write")
        self._only("Scheduled", "Confirmed")
        if getdate(self.appointment_date) != getdate(nowdate()):
            host.throw(_("This appointment is for {0}, not today.").format(self.appointment_date))
        self.check_deposit()
        if self.deposit_status not in DEPOSIT_OK:
            host.throw(_("Take the deposit of {0} (or have it waived) before checking the patient in.").format(self.deposit_required - flt(self.deposit_paid)), title=_("Deposit"))
        host.db.get_value("Healthcare Practitioner", self.practitioner, "name", for_update=True)
        last = host.get_all("Patient Appointment", filters={"practitioner": self.practitioner, "appointment_date": self.appointment_date, "queue_number": [">", 0]}, pluck="queue_number", order_by="queue_number desc", limit_page_length=1)
        queue = (cint(last[0]) if last else 0) + 1
        self.db_set({"status": "Checked In", "check_in_time": now_datetime(), "queue_number": queue, "deposit_status": self.deposit_status})
        host.publish_realtime("carematrix_patient_arrived", {"appointment": self.name, "practitioner": self.practitioner, "queue": queue})
        return {"status": "Checked In", "queue_number": queue}

    @host.whitelist()
    def mark_no_show(self, notes=None):
        self.check_permission("write")
        self._only("Scheduled", "Confirmed")
        when = get_datetime(f"{self.appointment_date} {self.appointment_time}")
        if not sch.no_show_allowed(when, now_datetime(), cint(appt.cfg("no_show_grace_minutes", 30))):
            host.throw(_("A no-show can only be recorded {0} minutes after the appointment time.").format(cint(appt.cfg("no_show_grace_minutes", 30))))
        self.db_set({"status": "No Show", "no_show": 1, "no_show_notes": notes})
        return {"status": "No Show"}

    @host.whitelist()
    def cancel_appointment(self, reason):
        self.check_permission("write")
        self._only("Scheduled", "Confirmed", "Checked In")
        if not strip_html(reason or "").strip():
            host.throw(_("Give the reason for cancelling."))
        when = get_datetime(f"{self.appointment_date} {self.appointment_time}")
        late = sch.is_late_cancellation(when, now_datetime(), cint(appt.cfg("late_cancellation_hours", 24)))
        self.db_set({"status": "Cancelled", "cancelled": 1, "cancellation_reason": reason, "cancelled_by": host.session.user, "cancellation_date": nowdate(), "late_cancellation": 1 if late else 0})
        if late and flt(self.deposit_paid):
            host.msgprint(_("This is a late cancellation. The deposit of {0} stays on the patient's account for billing to decide whether to keep or refund it.").format(self.deposit_paid), indicator="orange", alert=True)
        return {"status": "Cancelled", "late": bool(late)}

    @host.whitelist()
    def reschedule(self, new_date, new_time, reason=None):
        """Move to a new time: books the new slot (with all the usual checks), carries the deposit across, and releases the old one."""
        self.check_permission("write")
        self._only("Scheduled", "Confirmed")
        new = host.get_doc({"doctype": "Patient Appointment", "patient": self.patient, "practitioner": self.practitioner, "appointment_type": self.appointment_type, "appointment_date": new_date,
            "appointment_time": new_time, "duration": self.duration, "department": self.department, "reason_for_visit": self.reason_for_visit, "rescheduled_from": self.name,
            "overbooked": self.overbooked, "override_reason": self.override_reason, "override_approved_by": self.override_approved_by, "deposit_waived": self.deposit_waived,
            "deposit_waiver_reason": self.deposit_waiver_reason, "deposit_waiver_approved_by": self.deposit_waiver_approved_by})
        new.insert()
        for payment in host.get_all("Patient Payment", filters={"appointment": self.name, "purpose": "Appointment Deposit", "docstatus": 1}, pluck="name"):
            host.db.set_value("Patient Payment", payment, "appointment", new.name)
        new.check_deposit()
        host.db.set_value("Patient Appointment", new.name, {"deposit_paid": new.deposit_paid, "deposit_status": new.deposit_status})
        self.db_set({"status": "Cancelled", "cancelled": 1, "cancellation_reason": _("Rescheduled to {0}: {1}").format(new.name, reason or ""), "cancelled_by": host.session.user, "cancellation_date": nowdate()})
        return {"new_appointment": new.name}


# ---- jobs ---------------------------------------------------------------------------------------------------------
def release_unpaid_appointments():
    """Hourly: a booking still waiting for its deposit is released after the hold time, so the slot is not kept for someone who has not paid."""
    hours = cint(appt.cfg("appointment_deposit_hold_hours", 24))
    if not hours:
        return 0
    cutoff = now_datetime() - timedelta(hours=hours)
    released = 0
    for row in host.get_all("Patient Appointment", filters={"status": "Scheduled", "deposit_status": "Outstanding", "creation": ["<", cutoff]}, fields=["name", "patient", "appointment_date", "appointment_time"]):
        host.db.set_value("Patient Appointment", row.name, {"status": "Cancelled", "cancelled": 1, "cancellation_reason": _("Released: the deposit was not received within {0} hours.").format(hours), "cancellation_date": nowdate()})
        released += 1
    return released


def send_reminders():
    """Daily/hourly: a plain reminder (date, time, who) for appointments coming up. No clinical detail is ever put in a reminder."""
    if not cint(appt.cfg("send_appointment_reminder", 1)) and not cint(appt.cfg("appointment_reminder_enabled", 1)):
        return 0
    ahead = cint(appt.cfg("reminder_hours_before", 24)) or 24
    now = now_datetime()
    sent = 0
    for row in host.get_all("Patient Appointment", filters={"status": ["in", ["Scheduled", "Confirmed"]], "reminder_sent": 0, "appointment_date": ["between", [nowdate(), add_days(nowdate(), 2)]]},
            fields=["name", "patient_name", "patient_email", "appointment_date", "appointment_time", "practitioner_name"]):
        when = get_datetime(f"{row.appointment_date} {row.appointment_time}")
        if not (now <= when <= now + timedelta(hours=ahead)) or not row.patient_email:
            continue
        host.sendmail(recipients=[row.patient_email], subject=_("Appointment reminder"), delayed=True,
            message=_("<p>Dear {0},</p><p>This is a reminder of your appointment with {1} on <b>{2}</b> at <b>{3}</b>. Please arrive a little early. If you cannot come, please tell us in advance.</p>").format(
                host.escape_html(row.patient_name or ""), host.escape_html(row.practitioner_name or ""), row.appointment_date, str(row.appointment_time)[:5]))
        host.db.set_value("Patient Appointment", row.name, {"reminder_sent": 1, "reminder_sent_date": nowdate()})
        sent += 1
    return sent


# ---- whitelisted for the screens ------------------------------------------------------------------------------------
@host.whitelist()
def get_available_slots(practitioner, date, appointment_type=None):
    host.has_permission("Patient Appointment", "read", throw=True)
    return appt.available_slots(practitioner, date, appointment_type)


@host.whitelist()
def get_day_appointments(date, practitioner=None, department=None):
    host.has_permission("Patient Appointment", "read", throw=True)
    filters = {"appointment_date": date, "status": ["!=", "Cancelled"]}
    if practitioner:
        filters["practitioner"] = practitioner
    if department:
        filters["department"] = department
    return host.get_list("Patient Appointment", filters=filters, order_by="appointment_time asc", limit_page_length=300,
        fields=["name", "patient_name", "patient", "appointment_time", "end_time", "duration", "status", "appointment_type", "practitioner_name", "queue_number", "deposit_status", "reason_for_visit"])


@host.whitelist()
def mark_patient_arrived(appointment):
    host.get_doc("Patient Appointment", appointment).check_permission("write")
    return host.get_doc("Patient Appointment", appointment).check_in()
