# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Lab Test Result: results entry, interpretation and release.

Release chain (segregation of duties): entered by the performer -> verified by a second person -> approved
(a third role or the lead) -> submitted. Verification and approval are only possible through verify()/approve(),
as the logged-in practitioner, so the audit trail cannot be forged by editing a field.

Critical values create a task for the requesting clinician and stay flagged until that clinician acknowledges them.
"""
from carematrix import host, policy
from carematrix.host import _
import json
import re


from carematrix.base import CareDocument as Document
from carematrix.host import cint, date_diff, flt, getdate, now_datetime, nowdate, time_diff_in_seconds, get_datetime

from carematrix.utils.clinical import current_practitioner, fill_patient_info, practitioner_name

PARTNER = "Partner Laboratory"
CRITICAL = ("Critical Low", "Critical High")
FLAG_FOR = {"Normal": "Normal", "Low": "Low", "High": "High", "Critical Low": "Critical Low", "Critical High": "Critical High", "Noted": ""}


def interpret(value, row):
    """Banding of one numeric result against the parameter's limits."""
    def num(x):
        return None if x in (None, "") else flt(x)

    low, high, clow, chigh = num(row.low_normal), num(row.high_normal), num(row.critical_low), num(row.critical_high)
    if clow is not None and value < clow:
        return "Critical Low"
    if chigh is not None and value > chigh:
        return "Critical High"
    if low is not None and value < low:
        return "Low"
    if high is not None and value > high:
        return "High"
    return "Normal" if (low is not None or high is not None) else "Noted"


def parse_number(text):
    """A lab value typed as text -> float, or None when it is not unambiguous.

    "4.2" and "4,2" (decimal comma) are read; "1,000" is refused because it could be a thousand or one point zero,
    and guessing wrong would silently turn a normal result into a critical one.
    """
    t = str(text).strip().replace(" ", "")
    if re.fullmatch(r"-?\d+(\.\d+)?", t):
        return float(t)
    if re.fullmatch(r"-?\d+,\d{1,2}", t):
        return float(t.replace(",", "."))
    return None


def age_in_years(date_of_birth):
    return date_diff(nowdate(), getdate(date_of_birth)) // 365 if date_of_birth else None


class LabTestResult(Document):
    def validate(self):
        fill_patient_info(self)
        self.fetch_request_info()
        self.default_recorder()
        self.load_test_parameters()
        self.interpret_parameters()
        self.assess_overall_result()
        self.calculate_turnaround()
        self.guard_workflow_fields()
        self.derive_status()

    # ---- data ----------------------------------------------------------------------------------
    def fetch_request_info(self):
        req = host.db.get_value(
            "Lab Test Request", self.lab_request, ["practitioner", "clinical_indication", "priority", "request_date", "request_time", "fulfilment", "partner_facility"], as_dict=True
        ) if self.lab_request else None
        if req:
            self.result_source = PARTNER if req.fulfilment == PARTNER else "In-house"
            self.partner_facility = req.partner_facility if self.result_source == PARTNER else None
            self.requesting_practitioner = req.practitioner
            self.practitioner_name = practitioner_name(req.practitioner)
            self.clinical_indication = host.strip_html(req.clinical_indication or "")
            self.priority = req.priority
            self.request_datetime = get_datetime(f"{req.request_date} {req.request_time}") if req.request_date and req.request_time else None
        if self.test_master:
            cat = host.db.get_value("Lab Test Master", self.test_master, ["test_name", "test_category"], as_dict=True)
            if cat:
                self.test_name, self.test_category = cat.test_name, cat.test_category

    def default_recorder(self):
        """Whoever first saves the result is recorded as having entered it (the performer, or for a partner result the staff member who recorded it)."""
        if self.is_new() and not self.performed_by:
            self.performed_by = current_practitioner()
            self.performed_date = self.performed_date or now_datetime()

    def load_test_parameters(self):
        """On a new result, copy the test's parameters (with their limits) from the catalogue."""
        if not self.test_master or self.test_results:
            return
        master = host.get_doc("Lab Test Master", self.test_master)
        for p in master.test_parameters or []:
            self.append("test_results", {
                "parameter_name": p.parameter_name, "parameter_code": p.parameter_code, "unit": p.unit, "data_type": p.data_type or "Numeric",
                "normal_range": p.normal_range, "low_normal": p.low_normal, "high_normal": p.high_normal,
                "critical_low": p.critical_low, "critical_high": p.critical_high,
            })
        self.apply_age_sex_range(master)
        self.apply_reference_database()

    def apply_reference_database(self):
        """Prefer the most specific range in the reference database (sex, age, pregnancy) over the catalogue's generic limits."""
        from carematrix.carematrix.doctype.lab_reference_range.lab_reference_range import best_range

        for row in self.test_results or []:
            ref = best_range(self.test_master, row.parameter_name, self.patient)
            if ref:
                row.update({"low_normal": ref.normal_range_low, "high_normal": ref.normal_range_high, "critical_low": ref.critical_low, "critical_high": ref.critical_high,
                    "normal_range": ref.display_range, "unit": ref.unit or row.unit})

    def apply_age_sex_range(self, master):
        """A single-parameter test can carry age/sex specific normal ranges; use the one that fits this patient."""
        if len(self.test_results or []) != 1 or not master.reference_ranges:
            return
        dob, gender = host.db.get_value("Healthcare Patient", self.patient, ["date_of_birth", "gender"])
        age = age_in_years(dob)
        for r in master.reference_ranges:
            if r.gender not in (None, "", "All", gender):
                continue
            if age is not None and ((r.age_from not in (None, "") and age < cint(r.age_from)) or (r.age_to not in (None, "") and age > cint(r.age_to))):
                continue
            row = self.test_results[0]
            row.low_normal, row.high_normal = r.min_value, r.max_value
            row.normal_range = f"{r.min_value} - {r.max_value} {r.unit or ''}".strip()
            return

    # ---- interpretation ------------------------------------------------------------------------
    def interpret_parameters(self):
        for row in self.test_results or []:
            row.interpretation = ""
            if row.result_value in (None, "") or (row.data_type or "Numeric") != "Numeric":
                continue
            value = parse_number(row.result_value)
            if value is None:
                host.msgprint(_("{0}: '{1}' is not a clear number; it was not interpreted. Enter it with a decimal point.").format(row.parameter_name, row.result_value), alert=True, indicator="orange")
                continue
            row.numeric_value = value
            row.interpretation = interpret(value, row)
            row.abnormal_flag = FLAG_FOR[row.interpretation]

    def assess_overall_result(self):
        interps = [r.interpretation for r in self.test_results or [] if r.interpretation]
        self.critical_value = 1 if (any(i in CRITICAL for i in interps) or cint(self.partner_reported_critical)) else 0
        self.abnormal_flag = 1 if any(i in CRITICAL + ("Low", "High") for i in interps) else 0
        if self.critical_value:
            self.overall_result = "Critical"
            host.msgprint(_("CRITICAL VALUES: the requesting clinician must be told."), alert=True, indicator="red", title=_("Critical Lab Values"))
        elif self.abnormal_flag:
            self.overall_result = "Abnormal"
        elif interps and all(i in ("Normal", "Noted") for i in interps):
            self.overall_result = "Normal"
        else:
            self.overall_result = None

    def calculate_turnaround(self):
        if self.request_datetime and self.result_date and self.result_time:
            self.actual_turnaround_minutes = round(time_diff_in_seconds(get_datetime(f"{self.result_date} {self.result_time}"), self.request_datetime) / 60, 1)

    # ---- release chain ---------------------------------------------------------------------------
    def guard_workflow_fields(self):
        """verified_by / approved_by can only change through verify() / approve()."""
        before = self.get_doc_before_save()
        if self.flags.in_workflow or not before:
            return
        for f in ("verified_by", "verified_date", "approved_by", "approval_date", "result_approved"):
            if before.get(f) != self.get(f):
                host.throw(_("Use the Verify / Approve buttons; {0} cannot be edited directly.").format(host.label(self.doctype, f)))

    def has_all_values(self):
        if self.result_source == PARTNER and self.partner_report:
            return True  # the partner's own report is the result; typed values are optional
        rows = self.test_results or []
        return bool(rows) and all(r.result_value not in (None, "") for r in rows)

    def derive_status(self):
        if self.docstatus == 2:
            self.result_status = "Cancelled"
        elif cint(self.result_approved):
            self.result_status = "Amended" if self.amended_from else "Approved"
        elif self.verified_by:
            self.result_status = "Verified"
        elif self.has_all_values():
            self.result_status = "Completed"
        elif any(r.result_value not in (None, "") for r in self.test_results or []):
            self.result_status = "In Progress"
        else:
            self.result_status = "Pending"

    def _acting_practitioner(self):
        me = current_practitioner()
        if not me:
            host.throw(_("Your user is not linked to a Healthcare Practitioner record, so you cannot sign results."))
        return me

    @host.whitelist()
    def verify(self):
        self.check_permission("write")
        if self.docstatus != 0 or not self.has_all_values():
            host.throw(_("Enter every result before verification."))
        me = self._acting_practitioner()
        if me == self.performed_by:
            host.throw(_("The person who performed the test cannot verify it."))
        self.flags.in_workflow = True
        self.verified_by, self.verified_date = me, now_datetime()
        self.save()
        return {"status": self.result_status}

    @host.whitelist()
    def approve(self):
        self.check_permission("write")
        if not self.verified_by:
            host.throw(_("Verify the result before approving it."))
        me = self._acting_practitioner()
        if me == self.performed_by:
            host.throw(_("The person who performed the test cannot approve it."))
        if self.result_source == PARTNER and not self.partner_report:
            host.throw(_("Attach the partner laboratory's report before approving."))
        if self.result_source != PARTNER:
            self.check_quality_and_equipment()
        self.flags.in_workflow = True
        self.result_approved, self.approved_by, self.approval_date = 1, me, now_datetime()
        self.save()
        return {"status": self.result_status}

    def check_quality_and_equipment(self):
        """Patient results are released only against a passing QC run, from an instrument that is in service and in calibration."""
        from carematrix.carematrix.doctype.lab_equipment.lab_equipment import equipment_problem
        from carematrix.carematrix.doctype.lab_quality_control.lab_quality_control import qc_gate

        problem = equipment_problem(self.equipment_used)
        if problem:
            host.throw(problem, title=_("Equipment"))
        if cint(host.db.get_value("Lab Test Master", self.test_master, "quality_control_required")):
            gate = qc_gate(self.test_master, self.equipment_used)
            if not gate["ok"]:
                host.throw(gate["reason"], title=_("Quality control"))
            self.quality_control_passed = 1

    def before_submit(self):
        if self.result_source == PARTNER and not self.partner_report:
            host.throw(_("Attach the partner laboratory's report before submitting."))
        needs_approval = cint(host.db.get_single_value("CareMatrix Settings", "lab_result_approval_required"))
        if needs_approval and not cint(self.result_approved):
            host.throw(_("The result must be approved before it can be submitted."))
        if not needs_approval and not self.verified_by:
            host.throw(_("The result must be verified before it can be submitted."))

    # ---- after submit ------------------------------------------------------------------------------
    def on_submit(self):
        self.update_request_status()
        if cint(self.critical_value):
            self.notify_critical_value()

    def update_request_status(self):
        if not self.lab_request:
            return
        ordered = cint(host.db.get_value("Lab Test Request", self.lab_request, "test_count"))
        done = host.db.count("Lab Test Result", {"lab_request": self.lab_request, "docstatus": 1})
        host.db.set_value("Lab Test Request", self.lab_request, "request_status", "Completed" if ordered and done >= ordered else "In Progress")

    def notify_critical_value(self):
        """A task for the requesting clinician (their desk and a content-free e-mail). Values are never put in e-mail."""
        user = host.db.get_value("Healthcare Practitioner", self.requesting_practitioner, "user") if self.requesting_practitioner else None
        self.db_set({"critical_notified_to": self.requesting_practitioner, "critical_notified_on": now_datetime()})
        if user:
            host.assign_task(user, self.doctype, self.name, _("Critical laboratory result {0}: open and acknowledge.").format(self.name), "High")
            host.sendmail(recipients=[host.user_email(user)], subject=_("Critical lab result needs your attention"),
                message=_("<p>Critical laboratory result <b>{0}</b> is ready. Please open it in CareMatrix and acknowledge it.</p>").format(self.name), delayed=True)
        host.publish_realtime("carematrix_critical_result", {"result": self.name}, doctype=self.doctype, docname=self.name)

    @host.whitelist()
    def acknowledge_critical(self):
        self.check_permission("read")
        if not policy.can("lab.acknowledge"):
            host.throw(_("Only a clinician or laboratory scientist can acknowledge a critical result."))
        if not cint(self.critical_value) or self.docstatus != 1:
            host.throw(_("There is no submitted critical result to acknowledge."))
        self.db_set({"critical_acknowledged": 1, "critical_acknowledged_by": host.session.user, "critical_acknowledged_on": now_datetime()})
        host.close_tasks(self.doctype, self.name)
        return {"acknowledged": True}

    @host.whitelist()
    def mark_ai_reviewed(self):
        self.check_permission("read")
        if not policy.can("lab.acknowledge"):
            host.throw(_("Only a doctor can review AI-generated analysis."))
        self.db_set({"ai_reviewed": 1, "ai_reviewed_by": host.session.user})
        return {"reviewed": True}


# ---------------------------------------------------------------------------------------------------
#  AI assistance: optional, off by default, de-identified, audited, and never a substitute for review
# ---------------------------------------------------------------------------------------------------
SYSTEM_PROMPT = """You are a clinical pathology assistant. Interpret the laboratory results for a clinician.
Respond ONLY with one JSON object, no other text, with keys:
medical_summary (2-3 sentences), patient_summary (2 plain-language sentences, no jargon), urgency_level (Routine|Monitor|Urgent|Critical), confidence_score (0-1),
parameter_insights (list of {parameter, interpretation, medical_note, layman_note}), recommendations (max 4 of {title, detail}),
differential_considerations (max 3 of {condition, rationale}), follow_up_timeline (string).
You are decision support only; a clinician makes every decision. Do not invent values."""


def build_ai_prompt(doc):
    """The prompt contains no name, ID, address or date of birth: only an age band, sex and the results."""
    dob, gender = host.db.get_value("Healthcare Patient", doc.patient, ["date_of_birth", "gender"])
    age = age_in_years(dob)
    band = f"{age // 10 * 10}-{age // 10 * 10 + 9} years" if age is not None else "age unknown"
    lines = [
        f"- {r.parameter_name}: {r.result_value} {r.unit or ''} (reference {r.normal_range or 'n/a'}) -> {r.interpretation or 'not interpreted'}"
        for r in doc.test_results or []
    ]
    return (
        f"Patient: {gender or 'sex unknown'}, {band}\nTest: {doc.test_name}\nOverall: {doc.overall_result or 'n/a'}\n"
        f"Clinical indication: {doc.clinical_indication or 'not stated'}\nResults:\n" + "\n".join(lines)
    )


COLOURS = {"Normal": ("#16a34a", "#dcfce7", "#166534"), "Low": ("#ea580c", "#ffedd5", "#9a3412"), "High": ("#ea580c", "#ffedd5", "#9a3412"),
    "Critical Low": ("#dc2626", "#fee2e2", "#991b1b"), "Critical High": ("#dc2626", "#fee2e2", "#991b1b")}


def normalise_ai(data):
    """Make sure every key the screen reads exists, and derive colours from the interpretation (never trust the model for styling)."""
    data = data if isinstance(data, dict) else {}
    for key in ("medical_summary", "patient_summary", "follow_up_timeline", "urgency_level"):
        data[key] = str(data.get(key) or "")
    for key in ("parameter_insights", "recommendations", "differential_considerations"):
        data[key] = [x for x in (data.get(key) or []) if isinstance(x, dict)]
    try:
        data["confidence_score"] = max(0.0, min(1.0, float(data.get("confidence_score"))))
    except (TypeError, ValueError):
        data["confidence_score"] = None
    for item in data["parameter_insights"]:
        colour, bg, text = COLOURS.get(item.get("interpretation"), ("#6b7280", "#f3f4f6", "#374151"))
        item.update({"icon": "\U0001F52C", "status_color": colour, "badge_bg": bg, "badge_color": text, "layman_note": str(item.get("layman_note") or "")})
    for item in data["recommendations"]:
        item["icon"] = "\u27A1\uFE0F"
    return data


def parse_ai_json(raw):
    raw = (raw or "").strip()
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        raw = raw[4:] if raw.startswith("json") else raw
    return json.loads(raw)


@host.whitelist()
def run_ai_analysis(result_name):
    """Generate a draft interpretation. Works from the saved record (nothing is taken from the browser)."""
    doc = host.get_doc("Lab Test Result", result_name)
    doc.check_permission("read")
    if not policy.can("lab.acknowledge"):
        host.throw(_("You do not have access to AI assistance."))
    if not cint(host.db.get_single_value("CareMatrix Settings", "enable_ai_assistance")):
        return {"success": False, "error": _("AI assistance is switched off in CareMatrix Settings.")}
    key, model = host.conf.get("anthropic_api_key"), host.conf.get("carematrix_ai_model")
    if not (key and model):
        return {"success": False, "error": _("AI is not configured: set anthropic_api_key and carematrix_ai_model in the site config.")}
    if not any(r.result_value not in (None, "") for r in doc.test_results or []):
        return {"success": False, "error": _("Enter results first.")}
    try:
        import anthropic

        reply = anthropic.Anthropic(api_key=key).messages.create(
            model=model, max_tokens=1500, system=SYSTEM_PROMPT, messages=[{"role": "user", "content": build_ai_prompt(doc)}]
        )
        data = normalise_ai(parse_ai_json(reply.content[0].text))
    except ImportError:
        return {"success": False, "error": _("The 'anthropic' Python package is not installed on the server.")}
    except json.JSONDecodeError:
        return {"success": False, "error": _("The AI returned an unreadable reply. Try again.")}
    except Exception:
        host.log_error(title="CareMatrix AI lab analysis failed")
        return {"success": False, "error": _("The AI service could not be reached.")}
    doc.db_set({
        "ai_analysis_json": json.dumps(data), "ai_generated_by": host.session.user, "ai_generated_on": now_datetime(),
        "ai_model": model, "ai_reviewed": 0, "ai_reviewed_by": None,
    })
    return {"success": True, "data": data, "requires_review": True}


@host.whitelist()
def get_result_trend(patient, test_master, limit=10):
    host.has_permission("Lab Test Result", "read", throw=True)
    results = host.get_all("Lab Test Result", filters={"patient": patient, "test_master": test_master, "docstatus": 1},
                           fields=["name", "result_date", "result_time", "overall_result"], order_by="result_date desc, result_time desc", limit=min(cint(limit) or 10, 100))
    by = {r.name: r for r in results}
    params = host.get_all("Lab Test Parameter", filters={"parenttype": "Lab Test Result", "parent": ["in", list(by) or [""]]},
                          fields=["parent", "parameter_name", "result_value", "unit", "interpretation", "idx"])
    out = []
    for p in sorted(params, key=lambda p: (list(by).index(p.parent), p.idx or 0)):
        r = by[p.parent]
        out.append(host._dict(result_number=r.name, result_date=r.result_date, overall_interpretation=r.overall_result, parameter=p.parameter_name,
                              parameter_name=p.parameter_name, result_value=p.result_value, unit=p.unit, interpretation=p.interpretation))
    return out
