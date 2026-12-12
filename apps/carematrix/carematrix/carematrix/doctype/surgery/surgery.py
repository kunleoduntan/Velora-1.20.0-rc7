# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import cint, flt, get_datetime, nowdate, nowtime

from carematrix.utils.clinical import (
    fill_blank,
    fill_patient_info,
    fmt_minutes,
    minutes_between,
    notify_practitioner,
    practitioner_name,
)


class Surgery(Document):
    def validate(self):
        fill_patient_info(self)
        self.fetch_booking_info()
        self.surgeon_name = practitioner_name(self.primary_surgeon)
        self.validate_times()
        self.calculate_durations()
        self.calculate_blood_usage()
        self.calculate_implant_costs()
        self.calculate_costs()
        self.check_critical_events()

    # ---- data pulled from the linked booking -------------------------------------------------
    def fetch_booking_info(self):
        if not self.ot_booking:
            return
        bk = host.db.get_value(
            "OT Booking",
            self.ot_booking,
            ["operation_theatre", "scheduled_date", "primary_surgeon", "anesthesia_type", "anesthesiologist", "admission", "planned_procedure"],
            as_dict=True,
        )
        if bk:
            fill_blank(
                self,
                {
                    "operation_theatre": bk.operation_theatre,
                    "surgery_date": bk.scheduled_date,
                    "primary_surgeon": bk.primary_surgeon,
                    "anesthesia_type": bk.anesthesia_type,
                    "anesthesiologist": bk.anesthesiologist,
                    "admission": bk.admission,
                    "primary_procedure": bk.planned_procedure,
                },
            )

    # ---- validation ------------------------------------------------------------------------
    def validate_times(self):
        pairs = (
            ("actual_start_time", "actual_end_time", _("Surgery end time must be after start time.")),
            ("incision_time", "closure_time", _("Closure time must be after incision time.")),
            ("anesthesia_start_datetime", "anesthesia_end_datetime", _("Anesthesia end must be after anesthesia start.")),
        )
        for start, end, msg in pairs:
            if self.get(start) and self.get(end) and get_datetime(self.get(end)) <= get_datetime(self.get(start)):
                host.throw(msg)

    def before_submit(self):
        missing = []
        if not (self.actual_start_time and self.actual_end_time):
            missing.append(_("actual start and end time"))
        if not self.operative_findings:
            missing.append(_("operative findings"))
        if missing:
            host.throw(_("Record {0} before submitting the surgery.").format(", ".join(missing)))

    # ---- calculations ----------------------------------------------------------------------
    def calculate_durations(self):
        if self.actual_start_time and self.actual_end_time:
            self.duration = minutes_between(self.actual_start_time, self.actual_end_time)
            self.operative_time_display = fmt_minutes(self.duration)
        if self.incision_time and self.closure_time:
            self.skin_to_skin_minutes = minutes_between(self.incision_time, self.closure_time)
        if self.anesthesia_start_datetime and self.anesthesia_end_datetime:
            self.anesthesia_duration_minutes = minutes_between(self.anesthesia_start_datetime, self.anesthesia_end_datetime)

    def calculate_blood_usage(self):
        rows = self.blood_transfusions or []
        self.total_blood_units = sum(flt(r.units_transfused) for r in rows)
        self.total_blood_volume_ml = sum(flt(r.volume_ml) for r in rows)
        if rows:
            self.blood_transfusion_required = 1
            self.units_transfused = self.total_blood_units

    def calculate_implant_costs(self):
        total = 0.0
        for row in self.implants_used or []:
            row.amount = flt(row.unit_cost) * flt(row.quantity or 1)
            total += row.amount
        self.total_implant_cost = round(total, 2)

    def calculate_costs(self):
        self.surgery_subtotal = round(
            flt(self.surgery_charges)
            + flt(self.anesthesia_charges)
            + flt(self.ot_charges)
            + flt(self.consumables_cost)
            + flt(self.total_implant_cost)
            + flt(self.blood_cost)
            + flt(self.other_surgical_costs),
            2,
        )
        self.surgery_tax = round(self.surgery_subtotal * flt(self.tax_percentage) / 100, 2)
        self.total_charges = round(self.surgery_subtotal + self.surgery_tax, 2)

    def check_critical_events(self):
        critical = [e for e in self.intraoperative_events or [] if e.event_severity in ("Critical", "Major")]
        self.had_critical_events = 1 if critical else 0
        if critical:
            host.msgprint(
                _("{0} critical intra-operative event(s) recorded: {1}").format(
                    len(critical), ", ".join(e.event_type or _("Event") for e in critical[:3])
                ),
                alert=True,
                indicator="red",
            )

    # ---- lifecycle -------------------------------------------------------------------------
    def on_submit(self):
        self.db_set("surgery_status", "Completed")
        if self.ot_booking:
            host.db.set_value("OT Booking", self.ot_booking, "booking_status", "Completed")
        if self.operation_theatre:
            host.db.set_value("Operation Theatre", self.operation_theatre, "status", "Cleaning")
        from carematrix.utils import charges

        charges.safely("surgery charges", lambda: charges.charge_surgery(self))
        self.create_post_operative_note()
        notify_practitioner(
            self.primary_surgeon,
            _("Surgery completed: {0}").format(self.patient_name),
            _("<p>Surgery for <b>{0}</b> is complete (operative time {1}).<br>Please complete the Post-Operative Note.</p>").format(
                self.patient_name, self.operative_time_display or "-"
            ),
        )

    def create_post_operative_note(self):
        if host.db.exists("Post Operative Note", {"surgery": self.name, "docstatus": ["!=", 2]}):
            return
        note = host.new_doc("Post Operative Note")
        note.update(
            {
                "surgery": self.name,
                "patient": self.patient,
                "patient_name": self.patient_name,
                "surgeon": self.primary_surgeon,
                "surgery_name": self.primary_procedure,
                "surgery_date": self.surgery_date,
                "operation_theatre": self.operation_theatre,
                "note_date": nowdate(),
                "note_time": nowtime(),
                "procedure_performed": f"<p>{host.escape_html(self.primary_procedure or '')}</p>",
                "preoperative_diagnosis": self.preoperative_diagnosis,
                "postoperative_diagnosis": self.postoperative_diagnosis or self.preoperative_diagnosis,
                "anesthesia_type": self.anesthesia_type,
                "surgical_approach": self.surgical_approach,
                "estimated_blood_loss": self.estimated_blood_loss,
                "transferred_to": self.transferred_to,
            }
        )
        note.flags.ignore_mandatory = True  # a draft for the surgeon to complete
        note.insert(ignore_permissions=True)
        self.db_set("post_operative_note", note.name)

    def on_cancel(self):
        from carematrix.utils import billing, charges

        charges.safely("remove surgery charges", lambda: billing.remove_charges(self.doctype, self.name))
        self.db_set("surgery_status", "Cancelled")
        if self.ot_booking:
            host.db.set_value("OT Booking", self.ot_booking, "booking_status", "Cancelled")


@host.whitelist()
def get_surgery_stats(from_date=None, to_date=None, surgeon=None):
    """Completed-surgery statistics grouped by procedure type (permission-aware)."""
    host.has_permission("Surgery", "read", throw=True)
    filters = [["docstatus", "=", 1]]
    if from_date:
        filters.append(["surgery_date", ">=", from_date])
    if to_date:
        filters.append(["surgery_date", "<=", to_date])
    if surgeon:
        filters.append(["primary_surgeon", "=", surgeon])
    rows = host.get_all("Surgery", filters=filters, fields=["procedure_type", "duration", "total_charges", "had_critical_events"])
    out = host.group_rows(rows, "procedure_type", total=len, avg_time=lambda g: host.avg(g, "duration"), total_revenue=lambda g: sum(host.flt(r.total_charges) for r in g),
                          critical_cases=lambda g: sum(host.cint(r.had_critical_events) for r in g))
    return sorted(out, key=lambda r: r.total, reverse=True)
