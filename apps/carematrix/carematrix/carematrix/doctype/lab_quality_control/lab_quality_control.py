# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Lab Quality Control: one control-material result, judged against its target mean and SD with Westgard multi-rules.

A QC that FAILS blocks the release of patient results for that test until a later run passes (see qc_gate, used when a result is approved). A control past its expiry
date is not a valid control. The person who verifies must be a different person from the one who ran it."""


from carematrix import host, policy
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import add_to_date, cint, flt, get_datetime, getdate, now_datetime, nowdate

from carematrix.utils import lab
from carematrix.utils.clinical import at

HISTORY_RUNS = 9


def parse_value(text):
    """A QC value typed with a decimal point or comma; None if it is not a clear number."""
    from carematrix.carematrix.doctype.lab_test_result.lab_test_result import parse_number

    return parse_number(text)


class LabQualityControl(Document):
    def validate(self):
        self.fetch_info()
        self.check_control_and_people()
        self.judge()

    def fetch_info(self):
        master = host.db.get_value("Lab Test Master", self.test_master, ["test_name", "test_code", "department"], as_dict=True)
        if master:
            self.test_name, self.test_code, self.department = master.test_name, master.test_code, master.department
        eq = host.db.get_value("Lab Equipment", self.equipment, ["equipment_name"], as_dict=True) if self.equipment else None
        self.equipment_name = eq.equipment_name if eq else None

    def check_control_and_people(self):
        if self.control_expiry_date and self.qc_date and getdate(self.control_expiry_date) < getdate(self.qc_date):
            host.throw(_("The control material expired on {0}. A run with an expired control is not a valid QC.").format(self.control_expiry_date))
        if self.verified_by and self.verified_by == self.performed_by:
            host.throw(_("The person who ran the control cannot be the one who verifies it."))
        if self.qc_date and getdate(self.qc_date) > getdate(nowdate()):
            host.throw(_("The QC date cannot be in the future."))

    def previous_z(self):
        """Z-scores of earlier runs of the same control (same test, equipment and level), newest first."""
        filters = {"test_master": self.test_master, "qc_level": self.qc_level or "", "z_score": ["is", "set"], "name": ["!=", self.name or ""]}
        if self.equipment:
            filters["equipment"] = self.equipment
        rows = host.get_all("Lab Quality Control", filters=filters, fields=["z_score", "qc_date", "qc_time"], order_by="qc_date desc, qc_time desc", limit_page_length=HISTORY_RUNS)
        return [flt(r.z_score) for r in rows]

    def other_levels_today(self):
        """Z-scores of the OTHER control levels run today on the same test (and the same equipment, when one is named): for the R-4s rule."""
        rows = host.get_all("Lab Quality Control", filters={"test_master": self.test_master, "qc_date": self.qc_date, "qc_level": ["!=", self.qc_level or ""], "z_score": ["is", "set"], "name": ["!=", self.name or ""]}, fields=["z_score", "equipment"])
        return [flt(r.z_score) for r in rows if not self.equipment or r.equipment in (None, "", self.equipment)]

    def judge(self):
        value = parse_value(self.observed_value)
        if value is None:
            host.throw(_("'{0}' is not a clear number. Enter the observed value with a decimal point.").format(self.observed_value))
        if not flt(self.target_sd) > 0:
            host.throw(_("The target SD must be more than zero."))
        self.numeric_value = value
        self.z_score = lab.z_score(value, self.target_mean, self.target_sd)
        self.deviation = round(abs(value - flt(self.target_mean)) / flt(self.target_mean) * 100, 2) if flt(self.target_mean) else 0
        self.coefficient_of_variation = round(flt(self.target_sd) / flt(self.target_mean) * 100, 2) if flt(self.target_mean) else 0
        status, rules = lab.westgard(self.z_score, self.previous_z(), self.other_levels_today())
        self.has_violations = 1 if rules else 0
        self.westgard_violations = ", ".join(rules) or None
        self.qc_warning = 1 if status == "Warning" else 0
        self.qc_status = "Failed" if status == "Failed" else "Passed"
        self.result_status = {"Failed": "Out of Control", "Warning": "Warning", "Passed": "In Control"}[status]
        self.within_acceptable_range = 1 if status != "Failed" else 0
        self.overall_result = {"Failed": "Reject: hold patient results", "Warning": "Accept with warning", "Passed": "Accept"}[status]
        self.corrective_action_required = 1 if status == "Failed" else cint(self.corrective_action_required)

    def after_insert(self):
        self.db_set("qc_number", self.name)

    def on_update(self):
        if self.equipment:
            host.db.set_value("Lab Equipment", self.equipment, {"last_qc_date": self.qc_date, "qc_status": "Failed" if self.qc_status == "Failed" else "Passed"})
        if self.qc_status == "Failed":
            self.notify_failure()

    def notify_failure(self):
        """Tell the laboratory manager (and QA). No patient detail: a QC run has none."""
        text = _("QC FAILED: {0} on {1} ({2}). Rules broken: {3}. Hold patient results for this test until a run passes.").format(self.test_name or self.test_master, self.equipment_name or _("no equipment"), self.name, self.westgard_violations)
        manager = host.db.get_single_value("CareMatrix Settings", "lab_manager_email")
        if manager:
            host.sendmail(recipients=[manager], subject=_("QC failure: {0}").format(self.test_name or self.test_master), message=f"<p>{host.escape_html(text)}</p>", delayed=True)
        if not host.open_tasks(self.doctype, self.name):
            for user in policy.users_for("notify.quality", limit=3):
                host.assign_task(user, self.doctype, self.name, text, "High")
        host.publish_realtime("carematrix_qc_failed", {"qc": self.name, "test": self.test_master})


def qc_gate(test_master, equipment=None, on=None):
    """May patient results for this test be released? {"ok": bool, "reason": text, "run": the QC run}.

    No: if the latest run failed (until a later run passes), or there is no passing run inside the validity time (CareMatrix Settings; longer for weekly/monthly QC equipment)."""
    filters = {"test_master": test_master}
    if equipment:
        filters["equipment"] = equipment
    runs = host.get_all("Lab Quality Control", filters=filters, fields=["name", "qc_status", "qc_date", "qc_time"], order_by="qc_date desc, qc_time desc", limit_page_length=1)
    if not runs:
        return {"ok": False, "reason": _("No quality control has been run for this test."), "run": None}
    run = runs[0]
    if run.qc_status == "Failed":
        return {"ok": False, "reason": _("The latest quality control ({0}) FAILED. Results cannot be released until a run passes.").format(run.name), "run": run.name}
    freq = host.db.get_value("Lab Equipment", equipment, "qc_frequency") if equipment else None
    hours = max(cint(host.db.get_single_value("CareMatrix Settings", "qc_validity_hours")) or 24, lab.qc_validity_hours(freq) if freq not in (None, "Every Use", "Daily") else 0)
    ran = at(run.qc_date, run.qc_time) or get_datetime(f"{run.qc_date} 00:00:00")
    if ran < add_to_date(get_datetime(f"{on or nowdate()} 23:59:59") if on else now_datetime(), hours=-hours):
        return {"ok": False, "reason": _("The last passing quality control ({0}) is older than {1} hours. Run QC again.").format(run.name, hours), "run": run.name}
    return {"ok": True, "reason": "", "run": run.name}


@host.whitelist()
def get_qc_history(test_master=None, equipment=None, limit=30, days=None):
    host.has_permission("Lab Quality Control", "read", throw=True)
    if not (test_master or equipment):
        host.throw(_("Choose a test or an equipment."))
    filters = {}
    if test_master:
        filters["test_master"] = test_master
    if equipment:
        filters["equipment"] = equipment
    if days:
        filters["qc_date"] = [">=", host.add_days(nowdate(), -cint(days))]
    return host.get_list("Lab Quality Control", filters=filters, fields=["name", "qc_date", "qc_time", "qc_level", "test_name", "observed_value", "z_score", "qc_status", "westgard_violations"], order_by="qc_date desc, qc_time desc", limit_page_length=min(cint(limit) or 30, 200))


@host.whitelist()
def get_qc_statistics(test_master, equipment=None, days=30):
    """Run counts, pass rate and the mean and spread of the z-scores over a period: a drifting mean is an early warning before a rule breaks."""
    host.has_permission("Lab Quality Control", "read", throw=True)
    filters = {"test_master": test_master, "qc_date": [">=", host.add_days(nowdate(), -cint(days))]}
    if equipment:
        filters["equipment"] = equipment
    rows = host.get_all("Lab Quality Control", filters=filters, fields=["qc_status", "z_score"])
    zs = [flt(r.z_score) for r in rows if r.z_score is not None]
    mean = sum(zs) / len(zs) if zs else 0.0
    sd = (sum((z - mean) ** 2 for z in zs) / (len(zs) - 1)) ** 0.5 if len(zs) > 1 else 0.0
    return {"runs": len(rows), "failed": sum(1 for r in rows if r.qc_status == "Failed"), "pass_rate": round(100 * sum(1 for r in rows if r.qc_status != "Failed") / len(rows), 1) if rows else None, "mean_z": round(mean, 2), "sd_z": round(sd, 2)}
