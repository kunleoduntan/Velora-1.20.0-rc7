# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Medication Order: a ward (inpatient) order for one drug, from the prescriber to the pharmacist to the nurse.

Flow: the prescriber writes it -> the system raises safety alerts (allergy, duplicate therapy, interactions) -> a pharmacist verifies it
(a high-alert or controlled drug also needs a second, different person) -> verification schedules the doses on the MAR for nurses to give.
An allergy or major-interaction alert blocks verification until the prescriber's authorisation is recorded."""
from carematrix import host, policy
from carematrix.host import _
from datetime import datetime, timedelta


from carematrix.base import CareDocument as Document
from carematrix.utils.clinical import interaction_hits
from carematrix.host import add_days, cint, flt, getdate, nowdate, strip_html

from carematrix.utils.clinical import allergy_hits

ACTIVE = ("Pending", "Verified", "Dispensed", "Administered", "On Hold")
SERIOUS = ("Major", "Contraindicated")
UNIT_DAYS = {"Days": 1, "Weeks": 7, "Months": 30}
# usual ward dose times for each frequency (a hospital can change these in one place)
DOSE_TIMES = {
    "Once Daily": ["08:00:00"], "Morning": ["08:00:00"], "Bedtime": ["22:00:00"], "Twice Daily": ["08:00:00", "20:00:00"], "Every 12 hours": ["08:00:00", "20:00:00"],
    "Three Times Daily": ["06:00:00", "14:00:00", "22:00:00"], "Every 8 hours": ["06:00:00", "14:00:00", "22:00:00"],
    "Four Times Daily": ["06:00:00", "12:00:00", "18:00:00", "22:00:00"], "Every 6 hours": ["00:00:00", "06:00:00", "12:00:00", "18:00:00"],
    "Every 4 hours": ["00:00:00", "04:00:00", "08:00:00", "12:00:00", "16:00:00", "20:00:00"],
}


def dose_times(frequency):
    """Scheduled clock times for a frequency; [] for as-needed or continuous orders (nothing to pre-schedule)."""
    return list(DOSE_TIMES.get(frequency, []))


class MedicationOrder(Document):
    def validate(self):
        self.fetch_medication()
        self.validate_dose_and_dates()
        self.raise_alerts()
        if not self.order_status or self.order_status == "Draft":
            self.order_status = "Pending"

    def fetch_medication(self):
        med = host.db.get_value("Healthcare Medication", self.medication, ["medication_name", "generic_name", "medication_code", "dosage_form", "strength", "controlled_substance", "is_active"], as_dict=True)
        if not med:
            host.throw(_("Choose a medication from the drug master."))
        if not cint(med.is_active):
            host.throw(_("{0} is no longer active.").format(med.medication_name))
        self.update({"medication_name": med.medication_name, "generic_name": med.generic_name, "medication_code": med.medication_code})
        self.dosage_form = self.dosage_form or med.dosage_form
        self.high_alert_medication = 1 if (cint(med.controlled_substance) or cint(self.double_check_required)) else 0
        if self.high_alert_medication:
            self.double_check_required = 1

    def validate_dose_and_dates(self):
        if flt(self.dose) <= 0:
            host.throw(_("The dose must be more than zero."))
        if self.order_type in ("Inpatient", "Stat", "PRN", "Continuous") and not self.admission:
            host.throw(_("A ward order must be linked to the patient's admission."))
        if self.admission:
            patient = host.db.get_value("Patient Admission", self.admission, "patient")
            if patient != self.patient:
                host.throw(_("The admission belongs to a different patient."))
        self.order_date = self.order_date or nowdate()
        if self.start_date and getdate(self.start_date) < getdate(self.order_date):
            host.msgprint(_("The start date is before the order date."), alert=True, indicator="orange")
        if cint(self.duration) and self.duration_unit in UNIT_DAYS and self.start_date and not self.end_date:
            self.end_date = add_days(self.start_date, cint(self.duration) * UNIT_DAYS[self.duration_unit])
        if self.end_date and self.start_date and getdate(self.end_date) < getdate(self.start_date):
            host.throw(_("The end date cannot be before the start date."))

    def other_active_orders(self):
        return host.get_all("Medication Order", filters={"patient": self.patient, "order_status": ["in", list(ACTIVE)], "name": ["!=", self.name or ""]}, fields=["name", "medication", "generic_name", "start_date", "end_date"])

    def raise_alerts(self):
        hits = allergy_hits(self.patient, self.medication)
        self.allergy_alert = _("Recorded allergy matches: {0}").format(", ".join(hits)) if hits else None
        others = self.other_active_orders()
        dup = [o for o in others if (o.medication == self.medication or (self.generic_name and o.generic_name == self.generic_name)) and self.overlaps(o)]
        self.duplicate_therapy_alert = _("The patient already has an active order for this drug: {0}").format(", ".join(o.name for o in dup)) if dup else None
        found = interaction_hits(self.patient, [self.medication], exclude=("Medication Order", self.name))
        self.interaction_alert = "\n".join(text for _s, text in found) if found else None
        serious = any(sev in SERIOUS for sev, _t in found)
        self.requires_authorization = 1 if (hits or serious) else cint(self.requires_authorization)

    def overlaps(self, other):
        start, end = getdate(self.start_date or nowdate()), getdate(self.end_date) if self.end_date else None
        o_start, o_end = getdate(other.start_date) if other.start_date else None, getdate(other.end_date) if other.end_date else None
        return not ((end and o_start and end < o_start) or (o_end and start > o_end))

    # ---- verification (pharmacist), second check (high-alert), scheduling ----------------------------------------
    def _pharmacy_only(self):
        if not policy.can("pharmacy.dispense"):
            host.throw(_("Only pharmacy staff can verify medication orders."), host.PermissionError)

    @host.whitelist()
    def verify_order(self):
        self._pharmacy_only()
        self.check_permission("write")
        if self.order_status != "Pending":
            host.throw(_("Only a pending order can be verified."))
        if cint(self.requires_authorization) and not (self.authorization_number and strip_html(self.authorized_by or "").strip()):
            host.throw(_("This order has an allergy or major-interaction alert. Record the prescriber's authorisation (number and name) before verifying it."))
        self.db_set({"verified": 1, "verified_by": host.session.user, "verification_date": host.now_datetime()})
        if cint(self.double_check_required):
            return {"status": "Pending", "message": _("Verified. A second person must check this high-alert order before it is released.")}
        return self._release()

    @host.whitelist()
    def double_check_order(self):
        self._pharmacy_only()
        self.check_permission("write")
        if not cint(self.verified) or self.double_checked_by:
            host.throw(_("The order must be verified first, and not already double-checked."))
        if host.session.user == self.verified_by:
            host.throw(_("The second check must be done by a different person."))
        self.db_set("double_checked_by", host.session.user)
        return self._release()

    def _release(self):
        self.db_set("order_status", "Verified")
        made = generate_mar(self) if self.admission and self.order_type != "Outpatient" else 0
        return {"status": "Verified", "doses_scheduled": made}

    @host.whitelist()
    def hold_order(self, reason):
        self.check_permission("write")
        if not (reason or "").strip():
            host.throw(_("Give the reason for holding the order."))
        self.db_set({"order_status": "On Hold", "order_notes": (self.order_notes or "") + f"<p>On hold: {host.escape_html(reason)}</p>"})
        remove_future_doses(self)
        return {"status": "On Hold"}

    @host.whitelist()
    def cancel_order(self, reason):
        self.check_permission("write")
        if self.order_status in ("Completed", "Cancelled"):
            host.throw(_("This order is already {0}.").format(self.order_status))
        if not (reason or "").strip():
            host.throw(_("Give the reason for cancelling the order."))
        self.db_set({"order_status": "Cancelled", "order_notes": (self.order_notes or "") + f"<p>Cancelled: {host.escape_html(reason)}</p>"})
        remove_future_doses(self)
        return {"status": "Cancelled"}


def generate_mar(order, days=2):
    """Schedule MAR doses for today and the next day(s). Idempotent: a dose that already exists is not duplicated."""
    times = dose_times(order.frequency)
    if not times:
        return 0
    made, today = 0, getdate(nowdate())
    now = host.now_datetime()
    for offset in range(days):
        day = today + timedelta(days=offset)
        if order.start_date and day < getdate(order.start_date):
            continue
        if order.end_date and day > getdate(order.end_date):
            break
        for t in times:
            if offset == 0 and datetime.combine(day, datetime.strptime(t, "%H:%M:%S").time()) < now - timedelta(minutes=30):
                continue  # do not schedule doses whose time has already passed today
            if host.db.exists("Medication Administration Record", {"medication_order": order.name, "record_date": day, "scheduled_time": t, "docstatus": ["!=", 2]}):
                continue
            host.get_doc({
                "doctype": "Medication Administration Record", "patient": order.patient, "admission": order.admission, "record_date": day, "scheduled_time": t, "medication": order.medication,
                "prescribed_dose": f"{order.dose:g} {order.dose_unit or ''}".strip(), "route": order.route, "frequency": order.frequency, "medication_order": order.name,
            }).insert(ignore_permissions=True)
            made += 1
    host.db.set_value("Medication Order", order.name, "mar_generated_until", today + timedelta(days=days - 1))
    return made


def remove_future_doses(order):
    for name in host.get_all("Medication Administration Record", filters={"medication_order": order.name, "docstatus": 0, "status": ["in", ["Scheduled", "Delayed"]], "record_date": [">=", nowdate()]}, pluck="name"):
        host.delete_doc("Medication Administration Record", name, ignore_permissions=True)


def schedule_daily_doses():
    """Daily job: schedule the next doses of every verified ward order and complete the ones that have ended."""
    for name in host.get_all("Medication Order", filters={"order_status": "Verified", "admission": ["is", "set"]}, pluck="name"):
        order = host.get_doc("Medication Order", name)
        if order.end_date and getdate(order.end_date) < getdate(nowdate()):
            host.db.set_value("Medication Order", name, "order_status", "Completed")
        elif host.db.get_value("Patient Admission", order.admission, "admission_status") in ("Admitted", "Under Observation", "Active"):
            generate_mar(order)
