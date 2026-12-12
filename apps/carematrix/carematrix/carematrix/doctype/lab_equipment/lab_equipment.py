# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Lab Equipment: an analyser or instrument, with its calibration and service dates, QC state and value.

An instrument that is not Active, is Non-Operational or is OVERDUE for calibration must not be used to release patient results (see equipment_problem).
Maintenance and calibration are logged through the methods below, which keep an unalterable history and move the due dates."""


from carematrix import host, policy
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import add_to_date, cint, date_diff, flt, getdate, now_datetime, nowdate

from carematrix.utils import lab

UNUSABLE_STATUS = ("Inactive", "Under Maintenance", "Out of Service", "Retired")


class LabEquipment(Document):
    def validate(self):
        self.equipment_code = (self.equipment_code or "").upper().strip()
        self.equipment_id = self.equipment_code
        self.derive_due_dates()
        self.derive_age_and_value()
        self.derive_warranty()
        if self.equipment_status in ("Out of Service", "Retired", "Under Maintenance") and self.operational_status != "Non-Operational":
            self.operational_status = "Non-Operational"
        if self.equipment_status == "Out of Service" and not (self.out_of_service_reason or "").strip():
            host.throw(_("Give the reason the equipment is out of service."))

    def derive_due_dates(self):
        today = getdate(nowdate())
        if self.last_calibration_date and not self.next_calibration_date and self.calibration_frequency:
            self.next_calibration_date = lab.add_period(getdate(self.last_calibration_date), self.calibration_frequency)
        if self.last_maintenance_date and not self.next_maintenance_date and self.maintenance_frequency:
            self.next_maintenance_date = lab.add_period(getdate(self.last_maintenance_date), self.maintenance_frequency)
        nc = getdate(self.next_calibration_date) if self.next_calibration_date else None
        nm = getdate(self.next_maintenance_date) if self.next_maintenance_date else None
        self.calibration_status = lab.due_status(nc, today) if self.calibration_frequency else "Calibrated"
        self.days_to_calibration = date_diff(nc, today) if nc else None
        self.days_to_maintenance = date_diff(nm, today) if nm else None
        self.calibration_overdue = 1 if self.calibration_status == "Overdue" and self.calibration_frequency else 0
        self.maintenance_overdue = 1 if (nm and nm < today) else 0

    def derive_age_and_value(self):
        if not self.purchase_date:
            return
        today = getdate(nowdate())
        if getdate(self.purchase_date) > today:
            host.throw(_("The purchase date cannot be in the future."))
        self.age_days = date_diff(today, self.purchase_date)
        self.age_years = round(self.age_days / 365.25, 1)
        self.accumulated_depreciation, self.current_book_value = lab.straight_line(self.purchase_cost, self.salvage_value, self.age_years, cint(self.useful_life_years))

    def derive_warranty(self):
        if not self.warranty_expiry:
            self.warranty_status, self.days_to_warranty_expiry = "", None
            return
        days = date_diff(self.warranty_expiry, nowdate())
        self.days_to_warranty_expiry = days
        self.warranty_status = "Expired" if days < 0 else "Expiring Soon" if days <= 60 else "Active"

    def _may_service(self):
        if not policy.can("lab.equipment"):
            host.throw(_("Only laboratory or biomedical staff can record servicing."), host.PermissionError)

    def _history(self, line):
        return (self.service_history or "") + f"{now_datetime():%Y-%m-%d %H:%M} {host.session.user}: {line}\n"

    @host.whitelist()
    def log_maintenance(self, notes, date=None, provider=None, next_date=None):
        self._may_service()
        if not (notes or "").strip():
            host.throw(_("Say what was done."))
        when = getdate(date or nowdate())
        if when > getdate(nowdate()):
            host.throw(_("The service date cannot be in the future."))
        nxt = getdate(next_date) if next_date else (lab.add_period(when, self.maintenance_frequency) if self.maintenance_frequency else None)
        self.db_set({"last_maintenance_date": when, "next_maintenance_date": nxt, "service_history": self._history(f"Maintenance: {notes}" + (f" ({provider})" if provider else "")),
            "maintenance_overdue": 0, "days_to_maintenance": date_diff(nxt, nowdate()) if nxt else None})
        return {"next_maintenance_date": str(nxt) if nxt else None}

    @host.whitelist()
    def log_calibration(self, result="Passed", notes=None, date=None, certificate=None, next_date=None):
        """A calibration that FAILS takes the instrument out of service until it is recalibrated."""
        self._may_service()
        if result not in ("Passed", "Failed"):
            host.throw(_("The calibration result is Passed or Failed."))
        when = getdate(date or nowdate())
        if when > getdate(nowdate()):
            host.throw(_("The calibration date cannot be in the future."))
        if result == "Passed":
            nxt = getdate(next_date) if next_date else (lab.add_period(when, self.calibration_frequency) if self.calibration_frequency else None)
            self.db_set({"last_calibration_date": when, "next_calibration_date": nxt, "calibration_status": "Calibrated", "calibration_overdue": 0, "days_to_calibration": date_diff(nxt, nowdate()) if nxt else None,
                "calibration_certificate": certificate or self.calibration_certificate, "equipment_status": "Active" if self.equipment_status == "Out of Service" else self.equipment_status,
                "operational_status": "Operational" if self.equipment_status == "Out of Service" else self.operational_status, "service_history": self._history(f"Calibration passed. {notes or ''}".strip())})
        else:
            self.db_set({"equipment_status": "Out of Service", "operational_status": "Non-Operational", "out_of_service_reason": _("Failed calibration on {0}").format(when), "calibration_status": "Overdue",
                "calibration_overdue": 1, "service_history": self._history(f"Calibration FAILED: out of service. {notes or ''}".strip())})
        return {"result": result}


@host.whitelist()
def log_maintenance(equipment_name, maintenance_type, performed_by, notes="", next_date=None):
    doc = host.get_doc("Lab Equipment", equipment_name)
    doc.check_permission("write")
    doc.log_maintenance(f"{maintenance_type}. {notes}".strip(), provider=performed_by, next_date=next_date)
    return "success"


@host.whitelist()
def log_calibration(equipment_name, calibration_result, calibrated_by, certificate_number="", next_date=None):
    """'Pass' and 'Adjusted and Pass' are passes. 'Fail' and 'Partial Pass' are treated as FAILED: an instrument that only partly passes is not fit to release patient results."""
    doc = host.get_doc("Lab Equipment", equipment_name)
    doc.check_permission("write")
    result = "Passed" if calibration_result in ("Pass", "Adjusted and Pass", "Passed") else "Failed"
    doc.log_calibration(result, notes=f"By {calibrated_by}. Certificate {certificate_number}".strip(), next_date=next_date)
    return "success"


def equipment_problem(name, on=None):
    """Why this instrument must not be used for patient results today (None if it may be)."""
    if not name:
        return None
    row = host.db.get_value("Lab Equipment", name, ["equipment_name", "equipment_status", "operational_status", "calibration_frequency", "next_calibration_date"], as_dict=True)
    if not row:
        return _("The equipment record does not exist.")
    label = row.equipment_name or name
    if row.equipment_status in UNUSABLE_STATUS:
        return _("{0} is {1}.").format(label, row.equipment_status)
    if row.operational_status == "Non-Operational":
        return _("{0} is not operational.").format(label)
    if row.calibration_frequency and lab.due_status(getdate(row.next_calibration_date) if row.next_calibration_date else None, getdate(on or nowdate())) == "Overdue":
        return _("{0} is overdue for calibration.").format(label)
    return None


def refresh_equipment_status():
    """Daily: due dates move with the calendar. An instrument that has just become overdue for calibration is flagged to the laboratory manager once."""
    for name in host.get_all("Lab Equipment", filters={"equipment_status": ["not in", ["Retired"]]}, pluck="name"):
        doc = host.get_doc("Lab Equipment", name)
        before = doc.calibration_status
        doc.derive_due_dates()
        host.db.set_value("Lab Equipment", name, {"calibration_status": doc.calibration_status, "calibration_overdue": doc.calibration_overdue, "maintenance_overdue": doc.maintenance_overdue,
            "days_to_calibration": doc.days_to_calibration, "days_to_maintenance": doc.days_to_maintenance}, update_modified=False)
        if doc.calibration_status == "Overdue" and before != "Overdue":
            manager = host.db.get_single_value("CareMatrix Settings", "lab_manager_email")
            if manager:
                host.sendmail(recipients=[manager], subject=_("Calibration overdue: {0}").format(doc.equipment_name), message=_("<p>{0} is overdue for calibration and cannot be used for patient results.</p>").format(host.escape_html(doc.equipment_name)), delayed=True)
