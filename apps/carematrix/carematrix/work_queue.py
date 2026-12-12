"""My Work: every document that is waiting for the signed-in person, in one list; each row opens its form (doctype + name, the same as an inbox entry).

Two kinds of rows share one list:
  * Queues: live rules over documents that are waiting right now. Nothing is pushed, so a row disappears the moment the work is done, however it was done.
  * Tasks: one-off alerts raised for the person (a critical result, a held posting) that are still open in their inbox.

Who sees what, for each rule:
  1. They must be allowed to READ the document (Velora's own row and role permissions still decide; nothing is added here).
  2. Holding the rule's capability (Settings > Roles & Approvals; change it freely) shows every waiting document of that kind.
  3. Without the capability, a rule with an "own" field still shows the person the documents that name them (their own patient's result, their own draft).
Nothing is hard-coded to a role. An app adds a rule by adding one line to RULES; the rest (permissions, counting, inbox tasks) is shared.
"""
from carematrix import host, policy
from carematrix.host import _

PER_RULE = 25
SCAN = 200

# key, label, doctype, filters (what "waiting" means), capability (who works the queue), own (field, kind) for the person named on it, priority
RULES = [
    {"key": "rx.sign", "label": "Prescriptions to sign", "doctype": "Prescription", "filters": [["docstatus", "=", 0]], "capability": None, "own": ("practitioner", "practitioner"), "priority": "Medium"},
    {"key": "rx.dispense", "label": "Prescriptions to dispense", "doctype": "Prescription", "filters": [["docstatus", "=", 1], ["status", "in", ["Prescribed", "Partially Dispensed"]]], "capability": "pharmacy.dispense", "priority": "High"},
    {"key": "rx.refill", "label": "Refill requests to review", "doctype": "Prescription Refill Request", "filters": [["status", "in", ["Pending", "Under Review"]]], "capability": "refill.review", "priority": "Medium"},
    {"key": "mo.verify", "label": "Ward medication orders to verify", "doctype": "Medication Order", "filters": [["order_status", "=", "Pending"]], "capability": "pharmacy.dispense", "own": ("prescriber", "practitioner"), "priority": "High"},
    {"key": "mar.due", "label": "Doses on the chart", "doctype": "Medication Administration Record", "filters": [["docstatus", "=", 0], ["status", "=", "Scheduled"]], "capability": "work.nursing", "priority": "High"},
    {"key": "enc.open", "label": "Visits to complete", "doctype": "Patient Encounter", "filters": [["docstatus", "=", 0]], "capability": None, "own": ("practitioner", "practitioner"), "priority": "Medium"},
    {"key": "er.waiting", "label": "Emergency patients waiting", "doctype": "Emergency Visit", "filters": [["visit_status", "in", ["Arrived", "Triaged"]]], "capability": "emergency.clinician", "priority": "High"},
    {"key": "lab.collect", "label": "Samples to collect", "doctype": "Lab Sample Collection", "filters": [["collection_status", "=", "Scheduled"]], "capability": "work.lab", "priority": "Medium"},
    {"key": "lab.verify", "label": "Lab results to verify", "doctype": "Lab Test Result", "filters": [["docstatus", "=", 0]], "capability": "work.lab", "priority": "Medium"},
    {"key": "lab.critical", "label": "Critical lab results to acknowledge", "doctype": "Lab Test Result", "filters": [["docstatus", "=", 1], ["critical_value", "=", 1], ["critical_acknowledged", "=", 0]],
     "capability": "lab.acknowledge", "own": ("requesting_practitioner", "practitioner"), "priority": "High"},
    {"key": "lab.qc", "label": "Lab quality-control runs to review", "doctype": "Lab Quality Control", "filters": [["qc_status", "in", ["Failed", "Out of Range", "Pending Review"]]], "capability": "notify.quality", "priority": "High"},
    {"key": "rad.report", "label": "Imaging studies to report", "doctype": "Radiology Study", "filters": [["study_status", "=", "Completed"]], "capability": "radiology.report", "priority": "Medium"},
    {"key": "rad.draft", "label": "Radiology reports to finalise", "doctype": "Radiology Report", "filters": [["docstatus", "=", 0]], "capability": "radiology.report", "priority": "Medium"},
    {"key": "rad.critical", "label": "Critical imaging findings to acknowledge", "doctype": "Radiology Report", "filters": [["docstatus", "=", 1], ["critical_findings", "=", 1], ["critical_acknowledged", "=", 0]],
     "capability": "radiology.acknowledge", "own": ("requesting_practitioner", "practitioner"), "priority": "High"},
    {"key": "dis.plan", "label": "Planned discharges to complete", "doctype": "Patient Discharge", "filters": [["discharge_status", "=", "Planned"]], "capability": "work.nursing", "own": ("attending_physician", "practitioner"), "priority": "Medium"},
    {"key": "ot.book", "label": "Operations to confirm", "doctype": "Surgery Booking", "filters": [["booking_status", "=", "Scheduled"]], "capability": "work.theatre", "own": ("primary_surgeon", "practitioner"), "priority": "Medium"},
    {"key": "ot.postop", "label": "Post-operative notes to finish", "doctype": "Post Operative Note", "filters": [["docstatus", "=", 0]], "capability": "work.theatre", "own": ("surgeon", "practitioner"), "priority": "Medium"},
    {"key": "consent.pending", "label": "Consents waiting for a signature", "doctype": "Patient Consent Form", "filters": [["consent_status", "=", "Pending"]], "capability": "work.nursing", "own": ("practitioner", "practitioner"), "priority": "Medium"},
    {"key": "appt.today", "label": "Appointments to receive", "doctype": "Patient Appointment", "filters": [["status", "in", ["Scheduled", "Confirmed"]], ["appointment_date", "=", "@today"]], "capability": "work.reception", "own": ("practitioner", "practitioner"), "priority": "Medium"},
    {"key": "inv.draft", "label": "Invoices to issue", "doctype": "Patient Invoice", "filters": [["invoice_status", "=", "Draft"]], "capability": "notify.billing", "priority": "Medium"},
    {"key": "inv.overdue", "label": "Overdue invoices", "doctype": "Patient Invoice", "filters": [["invoice_status", "=", "Overdue"]], "capability": "notify.billing", "priority": "High"},
    {"key": "hmo.auth", "label": "Insurer authorisations to chase", "doctype": "HMO Authorization", "filters": [["status", "in", ["Draft", "Requested"]]], "capability": "notify.hmo", "priority": "Medium"},
    {"key": "hmo.claims", "label": "Claim batches to submit", "doctype": "HMO Claim Batch", "filters": [["status", "in", ["Draft", "Validated"]]], "capability": "claims.approve", "priority": "Medium"},
    {"key": "claim.denied", "label": "Denied claims to appeal", "doctype": "Insurance Claim", "filters": [["claim_status", "=", "Denied"], ["appeal_status", "=", "Not Filed"]], "capability": "notify.hmo", "priority": "Medium"},
    {"key": "protocol.approve", "label": "Treatment protocols to approve", "doctype": "Treatment Protocol", "filters": [["approval_status", "=", "Draft"]], "capability": "protocol.approve", "priority": "Medium"},
    {"key": "err.review", "label": "Medical error reports to review", "doctype": "Medical Error Report", "filters": [["report_status", "in", ["Submitted", "Under Review", "Investigation"]]], "capability": "notify.quality", "priority": "High"},
    {"key": "stores.requests", "label": "Material requests to approve", "doctype": "Material Request", "filters": [["request_status", "=", "Pending Approval"]], "capability": "work.stores", "priority": "Medium"},
]


def _today():
    return host.nowdate()


def _resolve(v):
    return _today() if v == "@today" else v


def _mine(user, kind):
    if kind == "user":
        return user
    return host.db.get_value("Healthcare Practitioner", {"user": user}, "name")


def _columns(doctype):
    from velora.meta.registry import registry
    return set(registry.get(doctype).column_names())


def _title(doctype, name, row):
    return row.get("patient_name") or row.get("patient") or name


def _visible(rule, user):
    """None when the person does not work this queue; otherwise the extra filter that narrows it to them ([] = everything waiting)."""
    cap = rule.get("capability")
    if (cap and policy.can(cap, user)) or policy.can("work.all", user):          # a role that oversees everything (administrators always hold it)
        return []
    own = rule.get("own")
    if own:
        field, kind = own
        who = _mine(user, kind)
        if who:
            return [[field, "=", who]]
    return None


def _run(rule, user, limit):
    if not host.registry.exists(rule["doctype"]) or not host.has_permission(rule["doctype"], "read"):
        return None
    narrow = _visible(rule, user)
    if narrow is None:
        return None
    cols = _columns(rule["doctype"])
    fields = ["name", "modified"] + [f for f in ("patient", "patient_name") if f in cols]
    filters = [[f, op, _resolve(v)] for f, op, v in rule["filters"]] + narrow
    rows = host.get_list(rule["doctype"], filters=filters, fields=fields, order_by="modified asc", limit=SCAN)
    return {"key": rule["key"], "label": _(rule["label"]), "doctype": rule["doctype"], "priority": rule["priority"], "count": len(rows), "capped": len(rows) >= SCAN,
            "items": [{"doctype": rule["doctype"], "name": r["name"], "title": _title(rule["doctype"], r["name"], r), "waiting_since": str(r.get("modified"))} for r in rows[:limit]]}


def _tasks(user, limit):
    rows = host.get_all("Notification Log", filters={"user": user, "read": 0, "rule": host.TASK_RULE}, fields=["name", "subject", "ref_doctype", "ref_name", "priority", "creation"], order_by="creation desc", limit=limit)
    return [{"task": r["name"], "doctype": r["ref_doctype"], "name": r["ref_name"], "title": r["subject"], "priority": "High" if r["priority"] in ("High", "Urgent") else "Medium", "raised_on": str(r["creation"])} for r in rows]


def _permitted_user():
    """Only a signed-in person has a work list; each queue then applies its own read permission and role rule."""
    if host.session.user in (None, "", "Guest"):
        host.throw(_("Sign in to see your work."), host.PermissionError)
    return host.session.user


@host.whitelist()
def my_work(per_queue=PER_RULE):
    """Everything waiting for me: queues (live) and open tasks. Only what I may read and what concerns me."""
    user = _permitted_user()
    limit = max(1, min(int(per_queue or PER_RULE), 100))
    queues = [q for q in (_run(r, user, limit) for r in RULES) if q and q["count"]]
    queues.sort(key=lambda q: (q["priority"] != "High", q["label"]))
    tasks = _tasks(user, limit)
    return {"total": sum(q["count"] for q in queues) + len(tasks), "queues": queues, "tasks": tasks}


@host.whitelist()
def my_work_count():
    """The number for the badge on the Hub."""
    _permitted_user()
    w = my_work(per_queue=1)
    return {"total": w["total"], "urgent": sum(q["count"] for q in w["queues"] if q["priority"] == "High") + len(w["tasks"])}
