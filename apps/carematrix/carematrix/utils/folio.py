"""The Health Folio: one immutable ledger entry for every signed clinical fact, and the access rules around it.

  * Every clinical document that is signed writes ONE Patient Health Event (idempotent: signing again updates the same entry, a cancelled source stays as 'Cancelled').
    A folio failure is logged and never blocks clinical work.
  * Who may see what: a practitioner with a treating relationship (they saw, admitted or booked the patient lately) sees the folio; anyone else with a clinical role must give a
    reason, which grants access for a few hours and is logged. Sensitive entries (mental health, HIV/STI, reproductive health, anything a doctor marks confidential) need a
    separate, reasoned request. Every opening of a folio is written to Folio Access, which nobody can edit.
  * The rules are pure functions (below the line) so they can be tested without a database.
"""
from carematrix import host, policy
from carematrix.host import _
import json
import re
from datetime import date, datetime, time, timedelta


from carematrix.host import add_days, cint, get_datetime, getdate, now_datetime, nowdate

MAX_SUMMARY = 1500
DEFAULT_TERMS = [("HIV", "HIV/STI"), ("antiretroviral", "HIV/STI"), ("ARV", "HIV/STI"), ("syphilis", "HIV/STI"), ("gonorrhoea", "HIV/STI"), ("gonorrhea", "HIV/STI"), ("chlamydia", "HIV/STI"),
    ("hepatitis B", "HIV/STI"), ("sexually transmitted", "HIV/STI"), ("depress", "Mental Health"), ("psychosis", "Mental Health"), ("psychotic", "Mental Health"), ("schizophren", "Mental Health"),
    ("bipolar", "Mental Health"), ("anxiety disorder", "Mental Health"), ("suicid", "Mental Health"), ("psychiatr", "Mental Health"), ("substance use", "Mental Health"), ("contracepti", "Reproductive Health"),
    ("termination of pregnancy", "Reproductive Health"), ("abortion", "Reproductive Health"), ("IVF", "Reproductive Health"), ("infertility", "Reproductive Health"), ("fertility", "Reproductive Health")]

# ---- which signed documents write which entries ---------------------------------------------------------------------------------------------------------
# type, date field, time field, practitioner field, summary lines [(label, field)], title template. submittable ones are written on submit; the others on every save.
SOURCES = {
    "Patient Encounter": dict(type="Visit", date="encounter_date", time="encounter_time", practitioner="practitioner", title="Consultation: {chief_complaint}", submittable=True,
        lines=[("Complaint", "chief_complaint"), ("Findings", "examination_findings"), ("Impression", "clinical_impression"), ("Diagnoses", "diagnosis_summary"), ("Notes", "encounter_notes")]),
    "Medical Consultation": dict(type="Visit", date="consultation_date", time="consultation_time", practitioner="practitioner", title="Consultation: {chief_complaint}", submittable=True,
        lines=[("Complaint", "chief_complaint"), ("Impression", "clinical_impression"), ("Plan", "treatment_plan"), ("Diagnoses", "diagnosis_summary")]),
    "Prescription": dict(type="Prescription", date="prescription_date", practitioner="practitioner", title="Prescription", submittable=True, lines=[("For", "diagnosis"), ("Instructions", "patient_instructions")]),
    "Pharmacy Dispensing": dict(type="Dispensing", date="dispensing_date", time="dispensing_time", title="Medicines dispensed", submittable=True, lines=[("Status", "dispensing_status")]),
    "Lab Test Result": dict(type="Lab Result", date="result_date", time="result_time", practitioner="requesting_practitioner", title="Lab result: {test_master}", submittable=True, lines=[("Status", "result_status")]),
    "Radiology Report": dict(type="Imaging Report", date="report_date", time="report_time", practitioner="reporting_radiologist", title="Imaging report", submittable=True,
        lines=[("Findings", "findings"), ("Impression", "impression"), ("Recommendations", "recommendations")]),
    "Surgery": dict(type="Surgery", date="surgery_date", time="surgery_time", practitioner="primary_surgeon", title="Surgery", submittable=True,
        lines=[("Before", "preoperative_diagnosis"), ("After", "postoperative_diagnosis_final"), ("Findings", "operative_findings")]),
    "Patient Admission": dict(type="Admission", date="admission_date", time="admission_time", practitioner="admitting_practitioner", title="Admitted: {admitting_diagnosis}", submittable=True,
        lines=[("Diagnosis", "admitting_diagnosis"), ("Complaint", "chief_complaint")]),
    "Patient Discharge": dict(type="Discharge", date="discharge_date", time="discharge_time", practitioner="discharging_practitioner", title="Discharged: {discharge_diagnosis}", submittable=True,
        lines=[("Diagnosis", "discharge_diagnosis"), ("Summary", "discharge_summary"), ("Follow up", "follow_up_with")]),
    "Medical Certificate": dict(type="Certificate", date="certificate_date", practitioner="practitioner", title="Medical certificate", submittable=True, lines=[("Fitness", "fitness_status")]),
    "Patient Immunization Record": dict(type="Immunization", date="immunization_date", practitioner="administered_by", title="Vaccination: {vaccine_name}, dose {dose_number}", submittable=True, lines=[("Series", "completion_status")]),
    "Patient Consent Form": dict(type="Consent", date="consent_date", time="consent_time", practitioner="practitioner", title="Consent: {consent_type}", submittable=True, lines=[("For", "procedure_treatment"), ("Status", "consent_status")]),
    "Patient Growth Chart": dict(type="Growth", date="measurement_date", practitioner="recorded_by", title="Growth measurement", submittable=True, lines=[("Weight kg", "weight"), ("Height cm", "height"), ("Flags", "growth_flags")]),
    "Patient Referral": dict(type="Referral", date="referral_date", practitioner="referring_physician", title="Referral", submittable=False, lines=[("Reason", "reason_for_referral"), ("Summary", "clinical_summary"), ("Diagnosis", "current_diagnosis")]),
    "Emergency Visit": dict(type="Emergency", date="arrival_date", time="arrival_time", title="Emergency attendance: {chief_complaint}", submittable=False, lines=[("Complaint", "chief_complaint"), ("Diagnosis", "final_diagnosis"), ("Status", "visit_status")]),
    "HMO Authorization": dict(type="Authorization", date="requested_on", title="HMO authorization: {request_type}", submittable=False, lines=[("Status", "status"), ("Approval code", "approval_code"), ("Valid to", "valid_to"), ("Approved", "approved_total"), ("Reason denied", "denial_reason")]),
    "Care Plan": dict(type="Care Plan", date="plan_date", practitioner="primary_physician", title="Care plan: {plan_title}", submittable=False, lines=[("Diagnosis", "primary_diagnosis"), ("Status", "care_plan_status")]),
}


# ======================================================================= pure rules (no database) =======================================================================
class _Safe(dict):
    def __missing__(self, key):
        return ""


def plain(text):
    """Text with markup removed and whitespace collapsed."""
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", str(text or ""))).strip()


def short(text, n=140):
    t = plain(text)
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


def build_summary(pairs, limit=MAX_SUMMARY):
    """'Label: value' lines for the values that are present, cut to the limit."""
    lines = [f"{label}: {plain(value)}" for label, value in pairs if plain(value)]
    text = "\n".join(lines)
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def event_datetime(d, t=None):
    """A date (str, date or datetime) with an optional time (str, time or timedelta) as one datetime; None when there is no date."""
    if not d:
        return None
    if isinstance(d, datetime):
        return d
    day = getdate(d) if not isinstance(d, date) else d
    if isinstance(t, timedelta):
        return datetime.combine(day, time()) + t
    if isinstance(t, time):
        return datetime.combine(day, t)
    if t:
        parts = [int(x) for x in str(t).split(".")[0].split(":")[:3]] + [0, 0]
        return datetime.combine(day, time(parts[0], parts[1], parts[2] if len(parts) > 2 else 0))
    return datetime.combine(day, time())


def classify(text, terms, flagged=False):
    """('Sensitive', category) when a doctor flagged it or it mentions a sensitive term; otherwise ('Normal', None)."""
    if flagged:
        return "Sensitive", "Doctor Flagged"
    low = (text or "").lower()
    for term, category in terms:  # a short term ("HIV") must be a whole word; a longer stem ("depress") matches inside words
        t = (term or "").strip().lower()
        if t and (re.search(r"(?<![a-z])" + re.escape(t) + r"(?![a-z])", low) if len(t) <= 4 else t in low):
            return "Sensitive", category
    return "Normal", None


def parse_duration_days(text):
    """'7 days', '2 weeks', '1 month', '10/7' as a number of days; None when it cannot be read."""
    t = (text or "").strip().lower()
    m = re.match(r"^(\d+)\s*/\s*7$", t)
    if m:
        return int(m.group(1))
    m = re.match(r"^(?:x\s*)?(\d+(?:\.\d+)?)\s*(day|days|d|week|weeks|wk|wks|month|months|mo)\b", t)
    if not m:
        return None
    n, unit = float(m.group(1)), m.group(2)
    return int(n * (1 if unit.startswith("d") else 7 if unit.startswith("w") else 30))


def medication_timeline(prescriptions, today):
    """Each medicine a patient was given, with start, stop and whether it is still running. prescriptions: [(date, [{"medication", "dosage", "frequency", "duration"}])].
    A course with a readable duration ends on its last day; one without a readable duration is treated as running for 30 days."""
    out = []
    for start, meds in prescriptions:
        for m in meds or []:
            days = parse_duration_days(m.get("duration"))
            end = start + timedelta(days=days) if days else None
            active = (end >= today) if end else (today - start).days <= 30
            out.append({"medication": m.get("medication"), "dosage": m.get("dosage"), "frequency": m.get("frequency"), "start": start, "end": end, "active": active, "duration_known": bool(days)})
    return sorted(out, key=lambda r: r["start"], reverse=True)


def event_conditions(user, practitioners, custodian, window_days, today, esc):
    """The SQL condition limiting which Patient Health Events a user may list. esc quotes a value (host.db.escape)."""
    t = "`tabPatient Health Event`"
    grants = f"select patient from `tabFolio Access` where user = {esc(user)} and expires_at > {esc(str(now_stamp()))}"
    sensitive_grants = grants + " and scope = 'Sensitive'"
    normal_sources = [f"{t}.patient in ({grants})"]
    if custodian:
        normal_sources.append("1 = 1")
    elif practitioners:
        names, cutoff = ", ".join(esc(p) for p in practitioners), esc(str(add_days(today, -int(window_days))))
        care = (f"select patient from `tabPatient Encounter` where docstatus = 1 and practitioner in ({names}) and encounter_date >= {cutoff} "
            f"union select patient from `tabPatient Admission` where docstatus = 1 and admitting_practitioner in ({names}) and (admission_status in ('Admitted', 'Under Observation') or admission_date >= {cutoff}) "
            f"union select patient from `tabPatient Appointment` where practitioner in ({names}) and status not in ('Cancelled', 'No Show') and appointment_date >= {cutoff}")
        normal_sources.append(f"{t}.patient in ({care})")
    return f"(({t}.sensitivity = 'Normal' and ({' or '.join(normal_sources)})) or ({t}.sensitivity = 'Sensitive' and {t}.patient in ({sensitive_grants})))"


def now_stamp():
    return now_datetime()


# ========================================================================= the ledger ===================================================================================
def _cfg(field, default=None):
    value = host.db.get_single_value("CareMatrix Settings", field)
    return default if value in (None, "") else value


def sensitive_terms():
    rows = host.get_all("Folio Sensitive Term", filters={"parenttype": "CareMatrix Settings"}, fields=["term", "category"])
    return [(r.term, r.category) for r in rows] or DEFAULT_TERMS


def _flagged(doc):
    if cint(doc.get("is_confidential")):
        return True
    enc = doc.get("encounter")
    return bool(enc and cint(host.db.get_value("Patient Encounter", enc, "is_confidential")))


def _practitioner(doc, field):
    p = doc.get(field) if field else None
    if not p or not host.db.exists("Healthcare Practitioner", p):
        return None, None, None
    row = host.db.get_value("Healthcare Practitioner", p, ["full_name", "department"], as_dict=True)
    return p, (row.full_name if row else None), (row.department if row else None)


def _episode(doc):
    return (doc.name if doc.doctype == "Patient Encounter" else doc.get("encounter")), (doc.name if doc.doctype == "Patient Admission" else doc.get("admission"))


def _items_summary(doc):
    """Medicines (prescription / dispensing) and parameters (lab) as readable lines, plus the structured form for prescriptions."""
    if doc.doctype == "Prescription":
        meds = [{"medication": r.medication_name, "dosage": r.dosage, "frequency": r.frequency, "duration": r.duration} for r in doc.get("prescription_items") or []]
        return [f"{m['medication']} {m['dosage'] or ''} {m['frequency'] or ''} {('for ' + m['duration']) if m['duration'] else ''}".strip() for m in meds], {"medications": meds}
    if doc.doctype == "Pharmacy Dispensing":
        return [f"{r.medication_name} x {r.dispensed_quantity}" for r in doc.get("dispensed_items") or []], None
    if doc.doctype == "Lab Test Result":
        rows = doc.get("test_results") or []
        return [f"{r.parameter_name}: {r.result_value} {r.unit or ''} {('(' + r.interpretation + ')') if r.interpretation else ''}".strip() for r in rows], {"critical": any("Critical" in (r.interpretation or "") for r in rows)}
    return [], None


def events_for(doc):
    """The ledger entries a signed document produces (a list of dicts ready for upsert_event)."""
    cfg = SOURCES.get(doc.doctype)
    if not cfg or not doc.get("patient"):
        return []
    when = event_datetime(doc.get(cfg["date"]), doc.get(cfg.get("time"))) or get_datetime(doc.get("creation") or now_datetime())
    prac, prac_name, dept = _practitioner(doc, cfg.get("practitioner"))
    encounter, admission = _episode(doc)
    item_lines, details = _items_summary(doc)
    pairs = [(label, doc.get(field)) for label, field in cfg["lines"]]
    if doc.doctype == "Medical Certificate" and cint(doc.get("disclose_diagnosis")):
        pairs.append(("Diagnosis", doc.get("diagnosis")))  # a certificate never discloses the diagnosis unless the doctor chose to
    if doc.doctype == "Medical Certificate" and doc.get("leave_from_date"):
        pairs.append(("Leave", f"{doc.get('leave_from_date')} to {doc.get('leave_to_date')}"))
    summary = build_summary(pairs + [("Items", "; ".join(item_lines))])
    title = short(cfg["title"].format_map(_Safe({k: plain(doc.get(k)) for k in re.findall(r"{(\w+)}", cfg["title"])})).strip(" :-"), 140) or cfg["type"]
    if details and details.get("critical"):
        title += " (CRITICAL)"
    terms, flagged = sensitive_terms(), _flagged(doc)
    base = {"patient": doc.patient, "patient_name": doc.get("patient_name"), "practitioner": prac, "practitioner_name": prac_name or doc.get("practitioner_name"), "department": dept, "encounter": encounter,
        "admission": admission, "source_doctype": doc.doctype, "source_name": doc.name, "event_datetime": when, "status": "Active"}

    def make(kind, key, title_, summary_, extra=None):
        sensitivity, category = classify(f"{title_} {summary_}", terms, flagged)
        return {**base, "event_type": kind, "title": title_, "summary": summary_, "event_key": f"{doc.doctype}|{doc.name}|{key}", "sensitivity": sensitivity, "sensitive_category": category,
            "details": json.dumps(extra) if extra else None}

    events = [make(cfg["type"], "main", title, summary, details)]
    if doc.doctype in ("Patient Encounter", "Medical Consultation"):
        for row in doc.get("diagnoses") or []:
            events.append(make("Diagnosis", f"dx|{row.name}", f"Diagnosis: {short(row.diagnosis, 100)}", build_summary([("Type", row.diagnosis_type), ("Status", row.clinical_status), ("Severity", row.severity), ("Onset", row.onset_date), ("Notes", row.notes)]),
                {"diagnosis": row.diagnosis, "code": row.diagnosis_code, "status": row.clinical_status, "chronic": cint(row.is_chronic)}))
    advice = {"Patient Encounter": [("Advice", "patient_instructions")], "Medical Consultation": [("Plan", "treatment_plan"), ("Advice", "patient_instructions"), ("Follow up", "follow_up_instructions")],
        "Patient Discharge": [("Instructions", "discharge_instructions"), ("Diet", "diet_instructions"), ("Wound care", "wound_care_instructions")], "Radiology Report": [("Recommendations", "recommendations")],
        "Surgery": [("After the operation", "postoperative_instructions")], "Prescription": [("Instructions", "patient_instructions")]}.get(doc.doctype)
    if advice:
        text = build_summary([(label, doc.get(field)) for label, field in advice] + ([("Review on", doc.get("follow_up_date"))] if doc.get("follow_up_date") else []))
        if text:
            events.append(make("Recommendation", "advice", f"Recommendation from {prac_name or 'the clinician'}", text))
    return events


def upsert_event(ev):
    """Write or refresh one ledger entry, keyed so the same source never produces a second one."""
    from carematrix.folio_security import tag_for
    ev = {**ev, "access_tag": tag_for(ev.get("patient"), ev.get("sensitivity"))}
    host.flags.carematrix_folio_write = True
    try:
        existing = host.db.get_value("Patient Health Event", {"event_key": ev["event_key"]}, "name")
        if existing:
            host.db.set_value("Patient Health Event", existing, {k: v for k, v in ev.items() if k != "event_key"}, update_modified=False)
            return existing
        doc = host.get_doc({"doctype": "Patient Health Event", **ev})
        doc.flags.ignore_permissions = True
        doc.insert()
        return doc.name
    finally:
        host.flags.carematrix_folio_write = False


def mark_cancelled(source_doctype, source_name):
    host.flags.carematrix_folio_write = True
    try:
        for name in host.get_all("Patient Health Event", filters={"source_doctype": source_doctype, "source_name": source_name}, pluck="name"):
            host.db.set_value("Patient Health Event", name, "status", "Cancelled", update_modified=False)
    finally:
        host.flags.carematrix_folio_write = False


def on_source_change(doc, method=None):
    """doc_events hook. Never raises: the health folio must not be able to stop clinical work."""
    try:
        cfg = SOURCES.get(doc.doctype)
        if not cfg:
            return
        if method in ("on_cancel", "on_trash") or doc.docstatus == 2:
            return mark_cancelled(doc.doctype, doc.name)
        if cfg["submittable"] and doc.docstatus != 1:
            return
        for ev in events_for(doc):
            upsert_event(ev)
    except Exception:
        host.log_error(title=f"Health folio: {getattr(doc, 'doctype', '?')} {getattr(doc, 'name', '?')}")


def backfill(batch=300):
    """Write ledger entries for everything signed before the folio existed. Safe to run again."""
    written = 0
    for doctype, cfg in SOURCES.items():
        if not host.db.table_exists(doctype):
            continue
        filters = {"docstatus": 1} if cfg["submittable"] else {"docstatus": ["<", 2]}
        for i, name in enumerate(host.get_all(doctype, filters=filters, pluck="name", order_by="creation asc"), 1):
            on_source_change(host.get_doc(doctype, name))
            written += 1
            if i % batch == 0:
                host.db.commit()
    host.db.commit()
    return written


# ====================================================================== who may open the folio ==========================================================================
def practitioners_of(user):
    return host.get_all("Healthcare Practitioner", filters={"user": user}, pluck="name")


def has_care_relationship(user, patient, today=None):
    """A practitioner who saw, admitted or booked this patient within the window."""
    names = practitioners_of(user)
    if not names:
        return False
    cutoff = add_days(today or nowdate(), -cint(_cfg("folio_care_window_days", 90)))
    if host.db.exists("Patient Encounter", {"patient": patient, "docstatus": 1, "practitioner": ["in", names], "encounter_date": [">=", cutoff]}):
        return True
    if host.db.exists("Patient Admission", {"patient": patient, "docstatus": 1, "admitting_practitioner": ["in", names], "admission_status": ["in", ["Admitted", "Under Observation"]]}):
        return True
    return bool(host.db.exists("Patient Appointment", {"patient": patient, "practitioner": ["in", names], "status": ["not in", ["Cancelled", "No Show"]], "appointment_date": [">=", cutoff]}))


def active_grant(user, patient, scope="Folio"):
    scopes = ["Folio", "Sensitive"] if scope == "Folio" else ["Sensitive"]
    return host.db.exists("Folio Access", {"user": user, "patient": patient, "scope": ["in", scopes], "expires_at": [">", now_datetime()]})


def folio_access(patient, user=None):
    """'treating', 'custodian', 'grant' or None: on what basis this user may open this patient's folio."""
    user = user or host.session.user
    if has_care_relationship(user, patient):
        return "treating"
    if policy.can("folio.custodian", user):
        return "custodian"
    return "grant" if active_grant(user, patient, "Folio") else None


def log_access(patient, scope, basis, reason=None, expires=None):
    """Write the audit entry. Routine treating or custodian opens are logged once an hour, so the trail is complete without being noise."""
    user = host.session.user
    if basis in ("Treating Relationship", "Custodian Role") and host.db.exists("Folio Access", {"user": user, "patient": patient, "basis": basis, "scope": scope, "accessed_at": [">", now_datetime() - timedelta(hours=1)]}):
        return None
    host.flags.carematrix_folio_write = True
    try:
        doc = host.get_doc({"doctype": "Folio Access", "user": user, "patient": patient, "scope": scope, "basis": basis, "reason": reason, "accessed_at": now_datetime(), "expires_at": expires})
        doc.flags.ignore_permissions = True
        doc.insert()
        return doc.name
    finally:
        host.flags.carematrix_folio_write = False


def event_query_conditions(user=None):
    """permission_query_conditions hook for Patient Health Event."""
    user = user or host.session.user
    if user == "Administrator":
        return ""
    return event_conditions(user, practitioners_of(user), policy.can("folio.custodian", user), cint(_cfg("folio_care_window_days", 90)), nowdate(), host.db.escape)


def event_has_permission(doc, ptype=None, user=None):
    """has_permission hook for a single Patient Health Event."""
    user = user or host.session.user
    if user == "Administrator" or ptype not in (None, "read"):
        return True if user == "Administrator" else None
    if doc.sensitivity == "Sensitive":
        return bool(active_grant(user, doc.patient, "Sensitive"))
    return bool(folio_access(doc.patient, user))


# ================================================================================ API ========================================================================================
@host.whitelist()
def request_access(patient, reason, scope="Folio"):
    """Open a patient's folio (or its sensitive entries) with a stated reason. The reason is kept, the access lasts a few hours, and it is visible to the privacy auditors."""
    host.has_permission("Patient Health Event", "read", throw=True)
    host.has_permission("Healthcare Patient", "read", patient, throw=True)
    if scope not in ("Folio", "Sensitive"):
        host.throw(_("Unknown scope."))
    if scope == "Sensitive":
        policy.require("folio.sensitive")
    if len(plain(reason)) < 10:
        host.throw(_("Give a real reason (at least a short sentence): it is recorded and reviewed."))
    if not host.db.exists("Healthcare Patient", patient):
        host.throw(_("Patient not found."))
    expires = now_datetime() + timedelta(hours=cint(_cfg("folio_grant_hours", 8)) or 8)
    log_access(patient, scope, "Reason Given", plain(reason), expires)
    return {"expires_at": str(expires), "scope": scope}


def _types(value):
    if not value:
        return []
    if isinstance(value, str):
        value = json.loads(value) if value.strip().startswith("[") else [v.strip() for v in value.split(",") if v.strip()]
    return list(value)


@host.whitelist()
def can_open(patient):
    """Does the caller already have a basis to open this folio? (The page uses it to ask for a reason up front.)"""
    host.has_permission("Patient Health Event", "read", throw=True)
    host.has_permission("Healthcare Patient", "read", patient, throw=True)
    return {"basis": folio_access(patient), "sensitive": bool(active_grant(host.session.user, patient, "Sensitive"))}


@host.whitelist()
def get_folio(patient, types=None, practitioner=None, from_date=None, to_date=None, encounter=None, admission=None, search=None, start=0, page_length=50):
    """A patient's health timeline, plus recommendations, problems and medicines. Refuses (asking for a reason) when the caller has no basis to open it."""
    host.has_permission("Patient Health Event", "read", throw=True)
    host.has_permission("Healthcare Patient", "read", patient, throw=True)
    basis = folio_access(patient)
    if not basis:
        host.throw(_("You have no treating relationship with this patient. State your reason to open the folio."), host.PermissionError, title=_("Reason required"))
    log_access(patient, "Folio", {"treating": "Treating Relationship", "custodian": "Custodian Role", "grant": "Reason Given"}[basis], None if basis != "grant" else "Opened under an earlier reasoned grant")
    sensitive_ok = bool(active_grant(host.session.user, patient, "Sensitive"))
    filters = {"patient": patient}
    for key, value in (("practitioner", practitioner), ("encounter", encounter), ("admission", admission)):
        if value:
            filters[key] = value
    if types:
        filters["event_type"] = ["in", _types(types)]
    if from_date and to_date:
        filters["event_datetime"] = ["between", [f"{from_date} 00:00:00", f"{to_date} 23:59:59"]]
    elif from_date:
        filters["event_datetime"] = [">=", f"{from_date} 00:00:00"]
    elif to_date:
        filters["event_datetime"] = ["<=", f"{to_date} 23:59:59"]
    fields = ["name", "event_datetime", "event_type", "title", "summary", "practitioner", "practitioner_name", "department", "encounter", "admission", "status", "sensitivity", "sensitive_category", "source_doctype", "source_name"]
    rows = [r for r in host.get_all("Patient Health Event", filters=filters, fields=fields, order_by="event_datetime desc") if r.sensitivity == "Normal" or sensitive_ok]  # defence in depth: the query condition does this too
    if search:
        needle = plain(search).lower()
        rows = [r for r in rows if needle in f"{r.title} {r.summary} {r.practitioner_name}".lower()]
    total, start, size = len(rows), max(0,cint(start)), max(1,min(cint(page_length) or 50, 200))
    hidden = 0 if sensitive_ok else host.db.count("Patient Health Event", {"patient": patient, "sensitivity": "Sensitive"})
    every = [r for r in host.get_all("Patient Health Event", filters={"patient": patient, "status": "Active"}, fields=["event_type", "title", "summary", "details", "event_datetime", "practitioner_name", "sensitivity"], order_by="event_datetime desc")
        if r.sensitivity == "Normal" or sensitive_ok]
    return {"access": basis, "events": rows[start : start + size], "total": total, "hidden_sensitive": hidden, "sensitive_access": sensitive_ok, "recommendations": [r for r in every if r.event_type == "Recommendation"][:100],
        "problems": problem_list(every), "medications": medication_lane(every)}


def problem_list(events):
    """The diagnoses on record, most recent first, one line per diagnosis."""
    seen, out = set(), []
    for e in events:
        if e.event_type != "Diagnosis":
            continue
        d = json.loads(e.details) if e.details else {}
        key = (d.get("diagnosis") or e.title).lower()
        if key not in seen:
            seen.add(key)
            out.append({"diagnosis": d.get("diagnosis") or e.title, "code": d.get("code"), "status": d.get("status"), "chronic": cint(d.get("chronic")), "since": e.event_datetime, "by": e.practitioner_name})
    return out


def medication_lane(events):
    pres = [(getdate(e.event_datetime), (json.loads(e.details) if e.details else {}).get("medications", [])) for e in events if e.event_type == "Prescription"]
    return medication_timeline(pres, getdate(nowdate()))


@host.whitelist()
def get_access_log(patient, limit=50):
    """Who opened this patient's folio, when and why (for the privacy auditors)."""
    host.has_permission("Folio Access", "read", throw=True)
    host.has_permission("Healthcare Patient", "read", patient, throw=True)
    return host.get_list("Folio Access", filters={"patient": patient}, fields=["user", "scope", "basis", "reason", "accessed_at", "expires_at"], order_by="accessed_at desc", limit_page_length=min(cint(limit) or 50, 200))


@host.whitelist()
def get_health_summary(patient):
    """A printable summary for the patient or for a referral: demographics, allergies, problems, current medicines and the last year's events. Sensitive entries are left out unless the caller has sensitive access."""
    host.has_permission("Patient Health Event", "read", throw=True)
    data = get_folio(patient, page_length=200)
    from carematrix.carematrix.doctype.healthcare_patient.healthcare_patient import get_patient_summary

    s, e = get_patient_summary(patient), host.escape_html
    cutoff = add_days(nowdate(), -365)
    recent = [r for r in data["events"] if getdate(r.event_datetime) >= getdate(cutoff) and r.status == "Active" and r.event_type != "Diagnosis"]
    li = lambda items: "".join(f"<li>{x}</li>" for x in items) or "<li>None recorded</li>"  # noqa: E731
    html = (f"<h2>{e(s['patient_name'])}: health summary</h2><p>{e(str(s.get('age') or ''))} &middot; {e(str(s.get('gender') or ''))} &middot; blood group {e(str(s.get('blood_group') or 'not recorded'))}</p>"
        f"<h3>Allergies</h3><ul>{li(e(str(a.get('allergen') or a.get('allergy_name') or a)) for a in s.get('allergies') or [])}</ul>"
        f"<h3>Problems</h3><ul>{li(e(p['diagnosis']) + (' (' + e(p['status']) + ')' if p.get('status') else '') for p in data['problems'])}</ul>"
        f"<h3>Current medicines</h3><ul>{li(e(str(m['medication'])) + ' ' + e(str(m.get('dosage') or '')) + ' ' + e(str(m.get('frequency') or '')) for m in data['medications'] if m['active'])}</ul>"
        f"<h3>Last 12 months</h3><ul>{li(e(str(r.event_datetime)[:10]) + ': ' + e(r.title) for r in recent)}</ul>"
        f"<p><small>{'Includes sensitive entries.' if data['sensitive_access'] else 'Sensitive entries are not included.'} Generated {e(str(now_datetime())[:16])} by {e(host.session.user)}.</small></p>")
    return {"html": html}
