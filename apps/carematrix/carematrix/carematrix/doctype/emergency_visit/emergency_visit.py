# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Emergency Visit: one attendance at the emergency department, from arrival to disposition.

  * The patient is never held up by paperwork: an unidentified patient can be registered in one step and updated later.
  * Triage sets the category and a target time to be seen; a visit still waiting past its target is flagged (a job checks every few minutes).
  * Vital signs feed a NEWS2 early-warning score. Scores alert; they never stop the clinician saving.
  * The status follows the facts (triaged, seen, disposed); a disposition needs what it implies: an admission record, a reason for leaving against advice, a time and cause of death.
"""
from carematrix import host, policy
from carematrix.host import _
from datetime import timedelta


from carematrix.base import CareDocument as Document
from carematrix.host import add_to_date, cint, flt, get_datetime, getdate, now_datetime, nowdate

from carematrix.utils import scores
from carematrix.utils.clinical import at, current_practitioner, fill_patient_info, minutes_between

ACTIVE = ("Arrived", "Triaged", "In Progress", "Under Observation")
DISPOSITION_STATUS = {
    "Discharged Home": "Discharged", "Admitted to Ward": "Admitted", "Admitted to ICU": "Admitted", "Transferred to Another Facility": "Transferred",
    "Left Against Medical Advice": "Left Against Medical Advice", "Left Without Being Seen": "Left Without Being Seen", "Died in ER": "Expired", "Observation": "Under Observation",
}


class EmergencyVisit(Document):
    def validate(self):
        self.fill_patient()
        self.arrival_datetime = at(self.arrival_date, self.arrival_time)
        self.read_vitals()
        self.calculate_charges()
        self.validate_disposition()
        self.derive_status()
        self.calculate_times()

    def fill_patient(self):
        info = fill_patient_info(self)
        if not info:
            return
        row = host.db.get_value("Healthcare Patient", self.patient, ["weight", "is_unidentified"], as_dict=True)
        self.patient_weight = row.weight if row else None
        self.unidentified_patient = cint(row.is_unidentified) if row else 0
        if not (self.allergies or "").strip():
            names = host.get_all("Patient Allergy Item", filters={"parent": self.patient, "parenttype": "Healthcare Patient", "status": "Active"}, pluck="allergen")
            self.allergies = ", ".join(names) if names else None

    def read_vitals(self):
        """Blood pressure is accepted as '120/80' or as the two numbers; NEWS2 is calculated from whatever was measured."""
        sbp, dbp = scores.parse_bp(self.blood_pressure)
        if sbp:
            self.systolic_bp, self.diastolic_bp = sbp, dbp
        elif self.systolic_bp and self.diastolic_bp:
            self.blood_pressure = f"{cint(self.systolic_bp)}/{cint(self.diastolic_bp)}"
        total, risk, action, _red = scores.news2(self.respiratory_rate, self.spo2, cint(self.on_oxygen), self.systolic_bp, self.pulse, self.avpu_score, self.temperature)
        self.news2_score, self.news2_risk, self.news2_action = total, risk, action
        if total >= 5:
            host.msgprint(_("NEWS2 is {0} ({1} risk): {2}").format(total, risk, action), title=_("Early warning"), indicator="red", alert=True)

    def calculate_charges(self):
        """Read from the bill raised for this visit's encounter, never typed."""
        by_kind = {}
        if self.encounter:
            invoices = host.get_all("Patient Invoice", filters={"encounter": self.encounter, "docstatus": ["!=", 2]}, pluck="name")
            if invoices:
                for r in host.get_all("Patient Invoice Item", filters={"parent": ["in", invoices], "parenttype": "Patient Invoice"}, fields=["kind", "amount"]):
                    by_kind[r.kind] = by_kind.get(r.kind, 0) + flt(r.amount)
        self.consultation_charges = round(by_kind.get("Consultation", 0), 2)
        self.procedure_charges = round(sum(by_kind.get(k, 0) for k in ("Procedure", "Laboratory", "Radiology", "Other", "Package", "Room")), 2)
        self.medication_charges = round(by_kind.get("Pharmacy", 0), 2)
        self.total_charges = round(flt(self.consultation_charges) + flt(self.procedure_charges) + flt(self.medication_charges), 2)

    _bill_total = True

    def validate_disposition(self):
        if not self.disposition:
            return
        d = self.disposition
        if not self.disposition_time:
            self.disposition_time = now_datetime()
        if self.arrival_datetime and get_datetime(self.disposition_time) < get_datetime(self.arrival_datetime):
            host.throw(_("The disposition time cannot be before the patient arrived."))
        if d in ("Admitted to Ward", "Admitted to ICU") and not self.admitted_to:
            host.throw(_("Create the admission first and link it under 'Admitted To'."))
        if d == "Left Without Being Seen" and self.doctor_seen_datetime:
            host.throw(_("The patient was seen by a doctor, so this is not 'Left Without Being Seen'. Choose 'Left Against Medical Advice' and give the reason."))
        if d == "Died in ER" and self.time_of_death and self.arrival_datetime and get_datetime(self.time_of_death) < get_datetime(self.arrival_datetime):
            host.throw(_("The time of death cannot be before arrival."))

    def derive_status(self):
        if self.disposition:
            self.visit_status = DISPOSITION_STATUS[self.disposition]
        elif self.doctor_seen_datetime or self.treatment_start_datetime:
            self.visit_status = "In Progress"
        elif self.triage_assessment:
            self.visit_status = "Triaged"
        else:
            self.visit_status = "Arrived"

    def calculate_times(self):
        self.triage_wait_minutes = max(0, int(minutes_between(self.arrival_datetime, self.triage_time, 0) or 0)) if self.triage_time else None
        self.door_to_doctor_minutes = max(0, int(minutes_between(self.arrival_datetime, self.doctor_seen_datetime, 0) or 0)) if self.doctor_seen_datetime else None
        end = self.disposition_time or (now_datetime() if self.visit_status in ACTIVE else None)
        self.total_los_minutes = max(0, int(minutes_between(self.arrival_datetime, end, 0) or 0)) if end else None
        if self.triage_time and self.triage_category:
            self.wait_target_time = add_to_date(get_datetime(self.triage_time), minutes=scores.CATEGORY_WAIT_MINUTES[self.triage_category])
            self.waiting_overdue = 1 if (self.visit_status in ("Arrived", "Triaged") and not self.doctor_seen_datetime and get_datetime(self.wait_target_time) < now_datetime()) else 0

    def on_update(self):
        self.record_death_on_patient()

    def record_death_on_patient(self):
        """A death in the emergency department is recorded on the patient so nothing else is booked for them."""
        if self.disposition == "Died in ER" and self.time_of_death:
            if not cint(host.db.get_value("Healthcare Patient", self.patient, "deceased")):
                when = get_datetime(self.time_of_death)
                host.db.set_value("Healthcare Patient", self.patient, {"deceased": 1, "date_of_death": when.date(), "patient_status": "Deceased"})
                host.msgprint(_("{0} has been recorded as deceased on the patient record.").format(self.patient_name), alert=True, indicator="orange")

    # ---- actions --------------------------------------------------------------------------------------------
    @host.whitelist()
    def mark_doctor_seen(self):
        self.check_permission("write")
        if not policy.can("emergency.clinician"):
            host.throw(_("Only a clinician can record that the patient has been seen."), host.PermissionError)
        if self.disposition:
            host.throw(_("This visit already has a disposition."))
        if not self.doctor_seen_datetime:
            self.db_set({"doctor_seen_datetime": now_datetime(), "visit_status": "In Progress", "waiting_overdue": 0})
            self.doctor_seen_datetime = now_datetime()
            self.calculate_times()
            self.db_set("door_to_doctor_minutes", self.door_to_doctor_minutes)
        return {"seen": str(self.doctor_seen_datetime)}

    @host.whitelist()
    def create_encounter(self):
        """Open the clinical encounter for this visit, so orders, prescriptions and billing hang off it like any other visit."""
        self.check_permission("write")
        host.has_permission("Patient Encounter", "create", throw=True)
        if self.encounter:
            return self.encounter
        enc = host.get_doc({
            "doctype": "Patient Encounter", "patient": self.patient, "practitioner": self.attending_physician, "encounter_type": "Emergency", "encounter_date": self.arrival_date,
            "encounter_time": self.arrival_time, "chief_complaint": self.chief_complaint, "visit_type": "Urgent",
            "vitals": [{"temperature": self.temperature, "pulse": self.pulse, "respiratory_rate": self.respiratory_rate, "bp_systolic": self.systolic_bp, "bp_diastolic": self.diastolic_bp, "oxygen_saturation": self.spo2}],
        })
        enc.insert()
        self.db_set("encounter", enc.name)
        return enc.name


def flag_overdue_waits():
    """Every few minutes: visits still waiting past their target time. Raises a live alert once per visit."""
    now = now_datetime()
    for name in host.get_all("Emergency Visit", filters={"visit_status": ["in", ["Arrived", "Triaged"]], "waiting_overdue": 0, "wait_target_time": ["<", now]}, pluck="name"):
        host.db.set_value("Emergency Visit", name, "waiting_overdue", 1, update_modified=False)
        host.publish_realtime("carematrix_er_overdue", {"visit": name})


@host.whitelist()
def get_active_patients():
    """The department board: everyone still in the department, most urgent first, then longest waiting."""
    host.has_permission("Emergency Visit", "read", throw=True)
    rows = host.get_list(
        "Emergency Visit", filters={"visit_status": ["in", list(ACTIVE)]},
        fields=["name", "patient_name", "patient_age", "patient_gender", "arrival_datetime", "triage_category", "chief_complaint", "visit_status", "news2_score", "attending_physician", "waiting_overdue", "wait_target_time", "has_safety_risk"],
        limit_page_length=200,
    )
    rows.sort(key=lambda r: (scores.CATEGORY_RANK.get(r.triage_category, 9), str(r.arrival_datetime or "")))
    return rows


@host.whitelist()
def get_er_dashboard_stats():
    host.has_permission("Emergency Visit", "read", throw=True)
    today = nowdate()
    active = host.get_all("Emergency Visit", filters={"visit_status": ["in", list(ACTIVE)]}, fields=["triage_category", "waiting_overdue"])
    todays = host.get_all("Emergency Visit", filters={"arrival_date": today}, fields=["visit_status", "triage_wait_minutes", "door_to_doctor_minutes", "disposition"])
    avg = lambda xs: round(sum(xs) / len(xs), 1) if xs else None  # noqa: E731
    by = {}
    for r in active:
        by[r.triage_category or "Not triaged"] = by.get(r.triage_category or "Not triaged", 0) + 1
    return {
        "in_department": len(active), "by_category": by, "waiting_past_target": sum(1 for r in active if cint(r.waiting_overdue)),
        "arrivals_today": len(todays), "avg_door_to_triage": avg([r.triage_wait_minutes for r in todays if r.triage_wait_minutes is not None]),
        "avg_door_to_doctor": avg([r.door_to_doctor_minutes for r in todays if r.door_to_doctor_minutes is not None]),
        "left_without_being_seen": sum(1 for r in todays if r.visit_status == "Left Without Being Seen"), "deaths": sum(1 for r in todays if r.visit_status == "Expired"),
    }
