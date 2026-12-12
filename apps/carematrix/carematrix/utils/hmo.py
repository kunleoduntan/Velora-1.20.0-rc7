"""The hospital's side of an HMO: enrollee verification, plan rules, authorisations (approval codes) and how they reach the bill.

  * Verification: who checked the enrollee, when, with what reference. A bill for an HMO patient is not issued without a valid verification (or an approved override).
  * Plans: an HMO plan carries cover, limits and per-service rules (excluded, needs authorisation, limited, own co-pay) and a drug formulary. A policy inherits the plan's blanks.
  * Authorisations: a request to the HMO and its answer (approval code, validity, approved items and amounts). Billing matches each line to an approval; the HMO is billed only up to
    what it approved, and an unauthorised line stays with the patient until it is approved.
  Pure rules come first (no database), the Frappe-facing functions after.
"""
from carematrix import host, policy
from carematrix.host import _
from datetime import datetime, time, timedelta


from carematrix.host import add_days, cint, flt, get_datetime, getdate, now_datetime, nowdate

from carematrix.utils import billing
from carematrix.utils import billing_math as bm

BLANKET_TYPES = ("Admission", "Emergency Notification")  # these approve the episode as a whole, up to the approved total
LIVE_STATUSES = ("Approved", "Partially Approved")
GOOD_RESULTS = ("Eligible", "Eligible with Limits")


# ================================================================ pure rules ==================================================================
def _norm(x):
    return (x or "").strip().lower()


def plan_rule(rules, kind, key):
    """The plan rule for a service: one naming the specific item beats one for the whole kind; None when the plan says nothing."""
    specific = [r for r in rules if r.get("kind") == kind and key and _norm(r.get("item")) == _norm(key)]
    general = [r for r in rules if r.get("kind") == kind and not _norm(r.get("item"))]
    return (specific or general or [None])[0]


def formulary_decision(formulary, medication, enforced):
    """('Covered' | 'Needs Authorization' | 'Excluded' | None, why). A drug not on an enforced formulary needs authorisation."""
    if not enforced:
        return None, None
    row = next((f for f in formulary if _norm(f.get("medication")) == _norm(medication)), None)
    if not row:
        return "Needs Authorization", "Not on the HMO's formulary"
    return row.get("status"), row.get("note") or None


def match_authorization(auths, kind, key, on, episode=None):
    """The approval covering this charge, as {"auth", "code", "item", "cap_key", "remaining"} (remaining None = no cap), or None.
    An approved item naming this service wins; otherwise an admission or emergency approval covers the whole episode up to its approved total."""
    episode = episode or {}
    on = getdate(on)
    for a in auths:
        if a.get("status") not in LIVE_STATUSES or (a.get("valid_from") and getdate(a["valid_from"]) > on) or (a.get("valid_to") and getdate(a["valid_to"]) < on):
            continue
        for it in a.get("items") or []:
            if it.get("item_status") == "Approved" and it.get("item_kind") == kind and key and _norm(it.get("item_key")) == _norm(key):
                capped = flt(it.get("approved_amount")) > 0
                if capped and flt(it["approved_amount"]) - flt(it.get("used_amount")) <= 0:
                    continue
                if flt(it.get("approved_quantity")) > 0 and flt(it.get("used_quantity")) >= flt(it["approved_quantity"]):
                    continue
                return {"auth": a["name"], "code": a.get("approval_code"), "item": it.get("name"), "cap_key": f"{a['name']}|{it.get('name')}" if capped else None,
                    "remaining": (flt(it["approved_amount"]) - flt(it.get("used_amount"))) if capped else None}
    for a in auths:
        if a.get("status") not in LIVE_STATUSES or a.get("request_type") not in BLANKET_TYPES or (a.get("valid_from") and getdate(a["valid_from"]) > on) or (a.get("valid_to") and getdate(a["valid_to"]) < on):
            continue
        same = (a.get("admission") and a["admission"] == episode.get("admission")) or (a.get("emergency_visit") and a["emergency_visit"] == episode.get("emergency_visit")) or (a.get("encounter") and a["encounter"] == episode.get("encounter"))
        if same or (not (a.get("admission") or a.get("emergency_visit") or a.get("encounter"))):
            capped = flt(a.get("approved_total")) > 0
            if capped and flt(a["approved_total"]) - flt(a.get("used_amount")) <= 0:
                continue
            return {"auth": a["name"], "code": a.get("approval_code"), "item": None, "cap_key": a["name"] if capped else None, "remaining": (flt(a["approved_total"]) - flt(a.get("used_amount"))) if capped else None}
    return None


def los_status(approved_days, used_days, alert_percent=80):
    """'OK', 'Alert' (the approved stay is nearly used) or 'Exceeded'; None when no stay was approved."""
    if not cint(approved_days):
        return None
    if cint(used_days) > cint(approved_days):
        return "Exceeded"
    return "Alert" if cint(used_days) / cint(approved_days) * 100 >= flt(alert_percent) else "OK"


def turnaround_hours(requested_on, responded_on):
    return round((get_datetime(responded_on) - get_datetime(requested_on)).total_seconds() / 3600, 1)


def verification_state(result, valid_until, now):
    """'Verified', 'Not Eligible' or 'Not Verified' for the latest verification."""
    if result == "Not Eligible":
        return "Not Eligible"
    return "Verified" if (result in GOOD_RESULTS and valid_until and get_datetime(valid_until) >= now) else "Not Verified"


def end_of_day(dt):
    d = get_datetime(dt)
    return datetime.combine(d.date(), time(23, 59, 59))


def notification_due(when, hours):
    return get_datetime(when) + timedelta(hours=cint(hours)) if (when and cint(hours)) else None


def plan_fills(policy, plan):
    """The fields a policy takes from its plan: those the policy leaves blank or zero."""
    out = {}
    for field in ("coverage_percentage", "copay_percentage", "annual_benefit_limit", "inpatient_limit", "outpatient_limit", "maternity_limit", "dental_limit", "optical_limit", "pharmacy_limit", "general_waiting_days"):
        if not flt(policy.get(field)) and flt(plan.get(field)):
            out[field] = plan[field]
    for field in ("preauthorization_required",):
        if not cint(policy.get(field)) and cint(plan.get(field)):
            out[field] = 1
    return out


def remaining_after(limit, used):
    return None if not flt(limit) else max(0.0, bm.money(flt(limit) - flt(used)))


# ============================================================ database-facing ==============================================================
def policy_hmo(policy_name):
    return host.db.get_value("Health Insurance Policy", policy_name, ["insurance_company", "hmo_plan", "enrollee_id", "is_our_facility_pcp", "patient"], as_dict=True) if policy_name else None


def plan_for_policy(policy_name):
    """{'rules': [...], 'formulary': [...], 'formulary_enforced': bool, 'requires_referral': bool} for the policy's HMO plan, or None."""
    row = policy_hmo(policy_name)
    if not row or not row.hmo_plan:
        return None
    rules = [dict(r) for r in host.get_all("HMO Plan Rule", filters={"parent": row.hmo_plan, "parenttype": "HMO Plan"}, fields=["kind", "item", "rule", "limit_amount", "limit_quantity", "copay_percentage", "note"])]
    formulary = [dict(r) for r in host.get_all("HMO Formulary Item", filters={"parent": row.hmo_plan, "parenttype": "HMO Plan"}, fields=["medication", "status", "max_quantity", "note"])]
    return {"plan": row.hmo_plan, "rules": rules, "formulary": formulary, "formulary_enforced": bool(cint(host.db.get_value("Healthcare Insurance Company", row.insurance_company, "formulary_enforced"))),
        "requires_referral": bool(cint(host.db.get_value("HMO Plan", row.hmo_plan, "requires_referral")))}


def rule_used(policy_name, kind, item, since):
    """Insurer money already paid on this plan rule's item (or kind) this policy year, for 'Limited' rules."""
    invoices = host.get_all("Patient Invoice", filters={"health_insurance_policy": policy_name, "docstatus": 1, "invoice_date": [">=", since]}, pluck="name")
    if not invoices:
        return 0.0
    filters = {"parent": ["in", invoices], "parenttype": "Patient Invoice", "kind": kind}
    if item:
        filters["item_key"] = item
    return bm.money(sum(flt(r) for r in host.get_all("Patient Invoice Item", filters=filters, pluck="insurance_amount")))


def prefetch_authorizations(patient):
    """The patient's live authorisations, each with its items, ready for match_authorization."""
    out = []
    for a in host.get_all("HMO Authorization", filters={"patient": patient, "status": ["in", list(LIVE_STATUSES)]},
            fields=["name", "status", "approval_code", "valid_from", "valid_to", "request_type", "admission", "encounter", "emergency_visit", "approved_total", "used_amount"]):
        d = dict(a)
        d["items"] = [dict(i) for i in host.get_all("HMO Authorization Item", filters={"parent": a.name, "parenttype": "HMO Authorization"}, fields=["name", "item_kind", "item_key", "item_status", "approved_quantity", "approved_amount", "used_quantity", "used_amount"])]
        out.append(d)
    return out


def refresh_authorization_usage(auth_name):
    """What the HMO has been billed against this approval, recomputed from the issued invoices (so it cannot drift)."""
    if not auth_name or not host.db.exists("HMO Authorization", auth_name):
        return None
    lines = host.get_all("Patient Invoice Item", filters={"authorization": auth_name, "parenttype": "Patient Invoice"}, fields=["parent", "authorization_item", "insurance_amount", "qty"])
    issued = set(host.get_all("Patient Invoice", filters={"name": ["in", sorted({l.parent for l in lines}) or [""]], "docstatus": 1}, pluck="name"))
    lines = [l for l in lines if l.parent in issued]
    for it in host.get_all("HMO Authorization Item", filters={"parent": auth_name, "parenttype": "HMO Authorization"}, pluck="name"):
        mine = [l for l in lines if l.authorization_item == it]
        host.db.set_value("HMO Authorization Item", it, {"used_amount": bm.money(sum(flt(l.insurance_amount) for l in mine)), "used_quantity": sum(flt(l.qty) for l in mine)}, update_modified=False)
    used = bm.money(sum(flt(l.insurance_amount) for l in lines))
    total = flt(host.db.get_value("HMO Authorization", auth_name, "approved_total"))
    host.db.set_value("HMO Authorization", auth_name, {"used_amount": used, "remaining_amount": max(0.0, bm.money(total - used)) if total else None}, update_modified=False)
    return used


def latest_verification(patient, policy=None, on=None):
    """The newest verification for the patient (and policy) that is still in force, or the newest at all if none is."""
    filters = {"patient": patient}
    if policy:
        filters["health_insurance_policy"] = policy
    rows = host.get_all("HMO Verification", filters=filters, fields=["name", "result", "valid_until", "referral_code", "referral_valid_until", "verification_datetime"], order_by="verification_datetime desc", limit_page_length=5)
    now = get_datetime(on) if on else now_datetime()
    live = [r for r in rows if verification_state(r.result, r.valid_until, now) == "Verified"]
    return (live or rows or [None])[0]


def verification_problem(patient, on=None):
    """Why this patient's HMO cover cannot be relied on yet (a message), or None when it can (or the patient is not insured)."""
    policy = billing.active_policy(patient, on)
    if not policy or not policy.get("name"):
        return None
    row = policy_hmo(policy["name"])
    hmo = host.db.get_value("Healthcare Insurance Company", row.insurance_company, ["verification_required", "requires_referral"], as_dict=True)
    if not hmo or not cint(hmo.verification_required):
        return None
    v = latest_verification(patient, policy["name"], on)
    state = verification_state(v.result, v.valid_until, get_datetime(on) if on else now_datetime()) if v else "Not Verified"
    if state == "Not Eligible":
        return _("The HMO reported this enrollee as not eligible ({0}).").format(v.name)
    if state != "Verified":
        return _("This enrollee has not been verified with {0} for this visit.").format(row.insurance_company)
    plan_needs = bool(cint(host.db.get_value("HMO Plan", row.hmo_plan, "requires_referral"))) if row.hmo_plan else False
    if (cint(hmo.requires_referral) or plan_needs) and not cint(row.is_our_facility_pcp):
        if not v.referral_code or (v.referral_valid_until and getdate(v.referral_valid_until) < getdate(on or nowdate())):
            return _("{0} needs a valid referral code from the patient's primary care provider.").format(row.insurance_company)
    return None


def sync_admission_authorization(adm):
    """An approved admission authorisation marks the admission as authorised (and supplies its code), so the deposit rule follows the real approval."""
    if not adm.patient or not adm.get("admission_date"):
        return
    for a in prefetch_authorizations(adm.patient):
        if a["request_type"] == "Admission" and (not a.get("admission") or a["admission"] == adm.name) and a.get("valid_to") and getdate(a["valid_to"]) >= getdate(adm.admission_date):
            adm.update({"authorization_obtained": 1, "authorization_number": a.get("approval_code"), "hmo_authorization": a["name"]})
            return


def ensure_emergency_notification(patient, source_doctype, source_name, when):
    """An emergency attendance or admission of an HMO enrollee starts a notification to the HMO, due within the HMO's window. One per episode."""
    policy = billing.active_policy(patient, getdate(when))
    if not policy or not policy.get("name"):
        return None
    row = policy_hmo(policy["name"])
    hours = cint(host.db.get_value("Healthcare Insurance Company", row.insurance_company, "emergency_notification_hours"))
    if not hours:
        return None
    field = {"Emergency Visit": "emergency_visit", "Patient Admission": "admission"}.get(source_doctype)
    if not field or host.db.exists("HMO Authorization", {"patient": patient, "request_type": "Emergency Notification", field: source_name, "status": ["!=", "Cancelled"]}):
        return None
    doc = host.get_doc({"doctype": "HMO Authorization", "patient": patient, "health_insurance_policy": policy["name"], "request_type": "Emergency Notification", "urgency": "Emergency", field: source_name,
        "notification_due_by": notification_due(when, hours), "clinical_justification": _("Emergency attendance: the HMO must be notified within {0} hours.").format(hours)})
    doc.flags.ignore_permissions = True
    doc.insert()
    return doc.name


def on_emergency_source(doc, method=None):
    """doc_events hook (after_insert) for Emergency Visit and an emergency Patient Admission. Never blocks clinical work."""
    try:
        if doc.doctype == "Patient Admission" and not (doc.get("admission_type") == "Emergency" or doc.get("admission_source") == "Emergency Department"):
            return
        when = doc.get("arrival_datetime") or doc.get("admission_datetime") or now_datetime()
        ensure_emergency_notification(doc.patient, doc.doctype, doc.name, when)
    except Exception:
        host.log_error(title=f"HMO emergency notification: {getattr(doc, 'name', '?')}")


def daily_hmo_jobs():
    """Daily: expire lapsed approvals; flag emergency notifications that are overdue; warn when an approved stay is nearly used or exceeded."""
    today, now = nowdate(), now_datetime()
    for name in host.get_all("HMO Authorization", filters={"status": ["in", list(LIVE_STATUSES)], "valid_to": ["<", today]}, pluck="name"):
        host.db.set_value("HMO Authorization", name, "status", "Expired")
    for a in host.get_all("HMO Authorization", filters={"request_type": "Emergency Notification", "status": ["in", ["Draft", "Requested"]], "notified_on": ["is", "not set"]}, fields=["name", "notification_due_by"]):
        if a.notification_due_by and get_datetime(a.notification_due_by) < now:
            host.db.set_value("HMO Authorization", a.name, "notification_overdue", 1)
            _task(a.name, _("Emergency notification {0} is overdue: tell the HMO now.").format(a.name))
    for a in host.get_all("HMO Authorization", filters={"request_type": "Admission", "status": ["in", list(LIVE_STATUSES)], "approved_days": [">", 0], "admission": ["is", "set"]}, fields=["name", "admission", "approved_days"]):
        adm = host.db.get_value("Patient Admission", a.admission, ["admission_datetime", "discharge_datetime", "admission_status"], as_dict=True)
        if not adm or adm.admission_status not in ("Admitted", "Under Observation") or not adm.admission_datetime:
            continue
        used = bm.room_nights(get_datetime(adm.admission_datetime), now)
        host.db.set_value("HMO Authorization", a.name, "days_used", used, update_modified=False)
        state = los_status(a.approved_days, used, cint(billing.cfg("hmo_los_alert_percent", 80)))
        if state in ("Alert", "Exceeded"):
            _task(a.name, _("Admission {0}: {1} of {2} approved days used. Ask the HMO for an extension.").format(a.admission, used, a.approved_days) if state == "Alert"
                else _("Admission {0} has run past its {1} approved days: the extra days are not covered until the HMO approves an extension.").format(a.admission, a.approved_days))


def _task(reference, text):
    host.assign_task(policy.users_for("notify.hmo", limit=3), "HMO Authorization", reference, text, "High")
