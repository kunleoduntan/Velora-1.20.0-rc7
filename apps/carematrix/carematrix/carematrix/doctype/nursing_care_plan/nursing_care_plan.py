# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Nursing Care Plan: a living plan (problems, goals, interventions) that nurses update every shift."""


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import cint, get_datetime, now_datetime

from carematrix.utils.clinical import fill_blank, practitioner_name

OPEN_STATES = ("Pending", "In Progress")
STANDARD_PROBLEMS = {
    "fall_risk": ("Risk for Falls", "Patient will not fall during the hospital stay", ("Moderate", "High")),
    "pressure_ulcer_risk": ("Risk for Pressure Ulcer", "Skin integrity is maintained throughout the stay", ("High", "Very High")),
}


class NursingCarePlan(Document):
    def validate(self):
        self.fetch_admission_info()
        self.attending_physician_name = practitioner_name(self.attending_physician)
        self.add_risk_based_problems()
        self.calculate_plan_stats()
        self.check_overdue_interventions()
        self.validate_status()

    def fetch_admission_info(self):
        adm = host.db.get_value(
            "Patient Admission",
            self.admission,
            ["patient", "patient_name", "patient_age", "patient_gender", "ward", "ward_name", "bed", "attending_physician", "primary_diagnosis", "acuity_level", "has_allergy", "isolation_required"],
            as_dict=True,
        )
        if adm:
            self.update(adm)

    def add_risk_based_problems(self):
        """On a new plan, add standard problems for the risks recorded on the admission."""
        if not self.is_new():
            return
        risks = host.db.get_value("Patient Admission", self.admission, ["fall_risk", "pressure_ulcer_risk"], as_dict=True) or {}
        present = {p.problem for p in self.nursing_problems or []}
        for field, (problem, goal, levels) in STANDARD_PROBLEMS.items():
            if risks.get(field) in levels and problem not in present:
                self.append("nursing_problems", {"problem": problem, "priority": "High", "status": "Active", "goal": goal})

    def calculate_plan_stats(self):
        problems, tasks = self.nursing_problems or [], self.nursing_interventions or []
        self.total_problems = len(problems)
        self.active_problems = sum(1 for p in problems if p.status == "Active")
        self.resolved_problems = sum(1 for p in problems if p.status == "Resolved")
        self.total_interventions = len(tasks)
        self.completed_interventions = sum(1 for t in tasks if t.status == "Completed")
        self.pending_interventions = sum(1 for t in tasks if t.status in OPEN_STATES)
        counted = [t for t in tasks if t.status != "Cancelled"]
        self.completion_percentage = round(sum(1 for t in counted if t.status == "Completed") / len(counted) * 100, 1) if counted else 0.0

    def check_overdue_interventions(self):
        now = now_datetime()
        overdue = [t.intervention_name for t in self.nursing_interventions or [] if t.status in OPEN_STATES and t.due_datetime and get_datetime(t.due_datetime) < now]
        self.has_overdue_interventions = 1 if overdue else 0
        self.overdue_intervention_list = ", ".join(overdue[:5])
        if overdue:
            host.msgprint(_("Overdue interventions: {0}").format(", ".join(overdue[:3]) + ("..." if len(overdue) > 3 else "")), alert=True, indicator="orange")

    def validate_status(self):
        if self.plan_status in ("Active", "Completed") and not self.nursing_problems:
            host.throw(_("Add at least one nursing problem before activating the care plan."))
        for p in self.nursing_problems or []:
            if p.status == "Resolved" and not p.resolved_date:
                p.resolved_date = host.today()

    @host.whitelist()
    def complete_intervention(self, intervention_idx, completion_notes=None):
        self.check_permission("write")
        if self.plan_status in ("Completed", "Discontinued"):
            host.throw(_("This care plan is {0}.").format(self.plan_status))
        idx = cint(intervention_idx)
        rows = self.nursing_interventions or []
        if not 0 <= idx < len(rows):
            host.throw(_("Intervention not found."))
        row = rows[idx]
        row.status, row.completed_datetime, row.completed_by = "Completed", now_datetime(), host.session.user
        if completion_notes:
            row.completion_notes = completion_notes
        self.save()
        return {"completed": True, "intervention": row.intervention_name}


@host.whitelist()
def get_care_plans_for_ward(ward):
    host.has_permission("Nursing Care Plan", "read", throw=True)
    rows = host.get_list(
        "Nursing Care Plan",
        filters={"ward": ward, "plan_status": "Active"},
        fields=["name", "patient_name", "bed", "acuity_level", "total_problems", "active_problems", "pending_interventions", "completion_percentage", "has_overdue_interventions", "primary_nurse as assigned_nurse", "plan_status as status"],
    )
    rows.sort(key=lambda r: (r.acuity_level or "9", r.patient_name or ""))
    return rows


@host.whitelist()
def get_standard_interventions(problem_type):
    """Standard nursing interventions for common problems (a starting point, to be individualised)."""
    host.has_permission("Nursing Care Plan", "read", throw=True)
    return {
        "Risk for Falls": ["Bed in lowest position and locked", "Call bell within reach at all times", "Non-slip footwear provided", "Side rails raised when patient is in bed", "Hourly rounding and toileting schedule", "Fall risk armband applied"],
        "Risk for Pressure Ulcer": ["Reposition every 2 hours", "Skin integrity assessment every 8 hours", "Pressure-relieving mattress", "Keep skin clean and dry", "Nutritional assessment and support", "Moisture barrier cream applied"],
        "Pain Management": ["Pain assessment (NRS/VAS) every 4 hours", "Administer analgesia as prescribed", "Non-pharmacological measures (positioning, cold)", "Document pain score and response", "Reassess 30 minutes after analgesia"],
        "Fluid/Electrolyte Imbalance": ["Strict fluid balance monitoring", "IV access maintained and patent", "Encourage oral fluids if permitted", "Monitor electrolytes as ordered", "Daily weight", "Assess for oedema each shift"],
        "Impaired Breathing": ["SpO2 monitoring (continuous or 4-hourly)", "Head of bed elevated 30-45 degrees", "Deep breathing exercises 4-hourly", "Supplemental oxygen as prescribed", "Suction as needed", "Respiratory physiotherapy"],
        "Infection Risk": ["Hand hygiene before and after patient contact", "Wound assessment and dressing as prescribed", "Temperature 4-hourly", "Isolation precautions maintained", "Aseptic technique for invasive procedures", "Antibiotics as prescribed; monitor response"],
    }.get(problem_type, [])
