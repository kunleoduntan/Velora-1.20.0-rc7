# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Care Plan: the multidisciplinary plan for a patient's ongoing care, with measurable goals and the interventions that serve them.

Goals that can be measured (a baseline, a current value and a target) work out their own progress, in either direction ("raise to 90", "lower to 130").
The plan's status moves only through the actions below; a plan can only be completed when every goal is settled. Reviews fall due on the plan's schedule and the
care coordinator is tasked; nothing about the patient goes out by e-mail."""


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import add_days, cint, flt, getdate, nowdate, strip_html

from carematrix.utils import records
from carematrix.utils.clinical import age_string, fill_blank

LIVE = ("Active", "On Hold", "Revised")


class CarePlan(Document):
    def validate(self):
        self.fill_patient()
        self.validate_dates()
        self.work_out_goals()
        self.set_review()
        self.care_plan_status = self.care_plan_status or "Active"

    def fill_patient(self):
        p = host.db.get_value("Healthcare Patient", self.patient, ["patient_name", "date_of_birth", "gender"], as_dict=True)
        if p:
            self.patient_name, self.patient_age, self.patient_gender = p.patient_name, age_string(p.date_of_birth), p.gender

    def validate_dates(self):
        if self.start_date and self.plan_date and getdate(self.start_date) < getdate(self.plan_date):
            host.throw(_("The plan cannot start before the day it was written."))
        if self.target_end_date and self.start_date and getdate(self.target_end_date) < getdate(self.start_date):
            host.throw(_("The target end date cannot be before the start date."))
        for row in self.care_interventions or []:
            if row.start_date and row.end_date and getdate(row.end_date) < getdate(row.start_date):
                host.throw(_("Intervention row {0}: it cannot end before it starts.").format(row.idx))

    def work_out_goals(self):
        today = getdate(nowdate())
        for g in self.care_goals or []:
            measured = records.goal_progress(g.baseline_value, g.current_value, g.target_value)
            if measured is not None:
                g.progress = measured
            g.status = records.goal_status(flt(g.progress) if g.progress not in (None, "") else None, g.status, getdate(g.target_date) if g.target_date else None, today)
            if g.status == "Achieved":
                g.progress = 100
        rows = [{"status": g.status, "progress": g.progress} for g in self.care_goals or []]
        self.goals_achieved, self.average_progress = records.plan_summary(rows)
        start = getdate(self.start_date) if self.start_date else None
        end = getdate(self.target_end_date) if self.target_end_date else None
        self.plan_duration_days = (end - start).days if (start and end) else None
        elapsed = (today - start).days if start else 0
        if self.care_plan_status in ("Active", "Revised"):
            self.progress_status = records.progress_status(elapsed, self.plan_duration_days, flt(self.average_progress))

    def set_review(self):
        base = getdate(self.last_evaluation_date or self.start_date or self.plan_date or nowdate())
        if not self.next_review_date:
            self.next_review_date = records.next_review(base, self.review_frequency)
        self.review_overdue = 1 if (self.care_plan_status == "Active" and self.next_review_date and getdate(self.next_review_date) < getdate(nowdate())) else 0

    # ---- the plan's life --------------------------------------------------------------------------------------
    def _change(self, allowed, status, **values):
        self.check_permission("write")
        if self.care_plan_status not in allowed:
            host.throw(_("A plan that is {0} cannot be changed to {1}.").format(self.care_plan_status, status))
        self.db_set({"care_plan_status": status, **values})

    @host.whitelist()
    def hold(self, reason):
        self.check_permission("write")
        if not strip_html(reason or "").strip():
            host.throw(_("Give the reason for putting the plan on hold."))
        self._change(("Active",), "On Hold", care_plan_notes=(self.care_plan_notes or "") + f"<p>On hold: {host.escape_html(reason)}</p>")

    @host.whitelist()
    def resume(self):
        self.check_permission("write")
        self._change(("On Hold",), "Active")

    @host.whitelist()
    def discontinue(self, reason):
        self.check_permission("write")
        if not strip_html(reason or "").strip():
            host.throw(_("Give the reason for discontinuing the plan."))
        self._change(LIVE, "Discontinued", care_plan_notes=(self.care_plan_notes or "") + f"<p>Discontinued: {host.escape_html(reason)}</p>")

    @host.whitelist()
    def complete(self):
        self.check_permission("write")
        open_goals = [g.idx for g in self.care_goals or [] if g.status in ("Not Started", "In Progress")]
        if open_goals:
            host.throw(_("Settle every goal (achieved, not achieved or revised) before completing the plan. Still open: row {0}.").format(", ".join(map(str, open_goals))))
        self._change(("Active", "Revised"), "Completed", next_review_date=None)

    @host.whitelist()
    def record_evaluation(self, summary):
        """A review: what was found, and when the next one is due."""
        self.check_permission("write")
        if not strip_html(summary or "").strip():
            host.throw(_("Write the evaluation."))
        today = getdate(nowdate())
        self.db_set({"last_evaluation_date": today, "evaluation_summary": summary, "next_review_date": records.next_review(today, self.review_frequency), "review_overdue": 0})
        return {"next_review_date": str(records.next_review(today, self.review_frequency) or "")}


@host.whitelist()
def update_goal_progress(care_plan, goal_name, current_value):
    """Record a new reading against a goal; progress, the goal's status and the plan summary are worked out from it."""
    doc = host.get_doc("Care Plan", care_plan)
    doc.check_permission("write")
    if doc.care_plan_status not in ("Active", "Revised"):
        host.throw(_("Only an active plan can be updated."))
    goal = next((g for g in doc.care_goals if g.name == goal_name), None)
    if not goal:
        host.throw(_("That goal is not on this plan."))
    goal.current_value = flt(current_value)
    doc.save()
    return {"progress": goal.progress, "status": goal.status, "goals_achieved": doc.goals_achieved, "average_progress": doc.average_progress}


@host.whitelist()
def get_active_care_plans(patient):
    host.has_permission("Care Plan", "read", throw=True)
    return host.get_list("Care Plan", filters={"patient": patient, "care_plan_status": ["in", list(LIVE)]},
        fields=["name", "plan_title", "primary_diagnosis", "start_date as plan_start_date", "target_end_date as plan_end_date", "average_progress as overall_progress", "care_plan_status as status", "primary_physician as assigned_practitioner"], order_by="start_date desc")


def remind_care_plan_reviews():
    """Daily: a plan whose review is due gets one task for its care coordinator (not repeated while it is open)."""
    for p in host.get_all("Care Plan", filters={"care_plan_status": "Active", "next_review_date": ["<=", nowdate()]}, fields=["name", "care_coordinator", "primary_physician"]):
        host.db.set_value("Care Plan", p.name, "review_overdue", 1)
        user = host.db.get_value("Healthcare Practitioner", p.care_coordinator or p.primary_physician, "user") if (p.care_coordinator or p.primary_physician) else None
        text = _("Care plan {0} is due for review.").format(p.name)
        if user:
            host.assign_task(user, "Care Plan", p.name, text, "Medium")
