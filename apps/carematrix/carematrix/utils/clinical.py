"""Small helpers shared by the clinical controllers (surgery group and others)."""
from carematrix import host
from carematrix.host import _
from carematrix.host import time_diff_in_seconds
from datetime import timedelta


from carematrix.host import get_datetime, cint, date_diff, flt, getdate, nowdate, to_timedelta

ROMAN = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V", 6: "VI"}


def roman(n) -> str:
    return ROMAN.get(cint(n), "I")


def fmt_minutes(total_minutes) -> str:
    total = max(0, round(flt(total_minutes)))
    hrs, mins = divmod(total, 60)
    return f"{hrs}h {mins}m" if hrs else f"{mins}m"


def minutes_between(start, end) -> int:
    """Whole minutes between two datetimes, never negative."""
    from carematrix.host import time_diff_in_seconds

    return max(0, round(time_diff_in_seconds(end, start) / 60))


def age_string(date_of_birth, on=None) -> str:
    if not date_of_birth:
        return ""
    days = date_diff(on or nowdate(), getdate(date_of_birth))
    if days < 0:
        return ""
    if days < 31:
        return f"{days} days"
    if days < 730:
        return f"{days // 30} months"
    return f"{days // 365} years"


def practitioner_name(practitioner) -> str | None:
    """Display name of a Healthcare Practitioner (the DocType stores it in full_name)."""
    return host.db.get_value("Healthcare Practitioner", practitioner, "full_name") if practitioner else None


def fill_patient_info(doc, with_biometrics=False):
    """Copy name, gender, blood group (and optionally weight/height/age) from Healthcare Patient onto doc, if the doc has those fields."""
    if not doc.get("patient"):
        return None
    fields = ["patient_name", "gender", "blood_group", "date_of_birth"]
    if with_biometrics:
        fields += ["weight", "height"]
    info = host.db.get_value("Healthcare Patient", doc.patient, fields, as_dict=True)
    if not info:
        return None
    meta = doc.meta
    for target, value in (
        ("patient_name", info.patient_name),
        ("patient_gender", info.gender),
        ("patient_blood_group", info.blood_group),
        ("patient_age", age_string(info.date_of_birth)),
    ):
        if meta.get_field(target) is not None:
            doc.set(target, value)
    return info


def fill_blank(doc, values: dict):
    """Set each field only if the document does not already have a value for it."""
    for fieldname, value in values.items():
        if value not in (None, "") and not doc.get(fieldname):
            doc.set(fieldname, value)


def bmi(weight_kg, height_cm):
    h = flt(height_cm) / 100
    return round(flt(weight_kg) / (h * h), 1) if h > 0 and flt(weight_kg) > 0 else 0


def time_plus_minutes(start, minutes):
    """(HH:MM:SS string, crossed_midnight) for a Time value plus a duration in minutes."""
    total = to_timedelta(start) + timedelta(minutes=cint(minutes))
    crossed = total >= timedelta(days=1)
    secs = int(total.total_seconds()) % 86400
    return f"{secs // 3600:02d}:{(secs % 3600) // 60:02d}:{secs % 60:02d}", crossed


def notify_practitioner(practitioner, subject, message):
    """E-mail a practitioner via their linked user. Queued, and never blocks or breaks the document save."""
    try:
        user = host.db.get_value("Healthcare Practitioner", practitioner, "user") if practitioner else None
        email = host.user_email(user) if user else None
        if email:
            host.sendmail(recipients=[email], subject=subject, message=message, delayed=True)
    except Exception:
        host.log_error(title="CareMatrix practitioner notification failed")


def current_practitioner():
    """Name of the Healthcare Practitioner linked to the logged-in user, or None."""
    return host.db.get_value("Healthcare Practitioner", {"user": host.session.user}, "name")


# ---- vital signs recorded on a visit (Consultation Vital Signs rows) -----------------------------------------------
# Decision-support thresholds, not diagnoses. Alerts must NEVER stop a clinician saving a record.
LIMITS = {"temperature_c": (25, 45), "bp_systolic": (40, 300), "pulse": (10, 300), "oxygen_saturation": (50, 100), "respiratory_rate": (2, 80)}


def _celsius(row):
    value = flt(row.get("temperature"))
    return round((value - 32) * 5 / 9, 1) if row.get("temperature_unit") == "\u00b0F" else value


def vital_row_alerts(row) -> list:
    """Critical readings in one row of vitals (temperature is judged in Celsius whatever unit was typed)."""
    out = []
    sbp, hr, spo2, rr = flt(row.get("bp_systolic")), flt(row.get("pulse")), flt(row.get("oxygen_saturation")), flt(row.get("respiratory_rate"))
    temp = _celsius(row) if row.get("temperature") else 0
    if sbp >= 180:
        out.append(f"Hypertensive crisis (BP {sbp:g}/{flt(row.get('bp_diastolic')):g})")
    elif sbp and sbp < 90:
        out.append(f"Hypotension (SBP {sbp:g})")
    if hr > 150:
        out.append(f"Tachycardia (pulse {hr:g})")
    elif hr and hr < 40:
        out.append(f"Severe bradycardia (pulse {hr:g})")
    if spo2 and spo2 < 90:
        out.append(f"Low oxygen saturation (SpO2 {spo2:g}%)")
    if rr > 30 or (rr and rr < 8):
        out.append(f"Abnormal respiratory rate ({rr:g})")
    if temp and (temp >= 40 or temp < 35):
        out.append(f"Abnormal temperature ({temp:g} C)")
    return out


def vital_row_problems(row) -> list:
    """Readings that cannot be real (typing errors). Warn on a draft; block only when the document is being finalised."""
    out = []
    readings = {"temperature_c": _celsius(row) if row.get("temperature") else 0, "bp_systolic": row.get("bp_systolic"), "pulse": row.get("pulse"),
        "oxygen_saturation": row.get("oxygen_saturation"), "respiratory_rate": row.get("respiratory_rate")}
    for key, (lo, hi) in LIMITS.items():
        v = flt(readings[key])
        if v and not lo <= v <= hi:
            out.append(f"{key.replace('_', ' ')} {v:g} is outside {lo}-{hi}")
    if flt(row.get("bp_systolic")) and flt(row.get("bp_diastolic")) and flt(row.get("bp_systolic")) <= flt(row.get("bp_diastolic")):
        out.append("systolic pressure must be higher than diastolic")
    return out


def allergy_hits(patient, medication) -> list:
    """Active recorded allergies of the patient that match the medication (deliberately over-cautious: names, brands, ingredients, class)."""
    from carematrix.carematrix.doctype.medication_administration_record.medication_administration_record import allergy_matches, medication_terms

    allergens = host.get_all("Patient Allergy Item", filters={"parent": patient, "parenttype": "Healthcare Patient", "status": "Active"}, pluck="allergen")
    if not allergens:
        return []
    med = host.db.get_value("Healthcare Medication", medication, ["medication_name", "generic_name", "brand_names", "active_ingredients", "therapeutic_class", "pharmacological_class"], as_dict=True)
    return allergy_matches(allergens, medication_terms(med or {}))


def licence_problem(practitioner):
    """Why this practitioner may not sign clinical documents today (None if they may): inactive, or an expired licence or registration."""
    row = host.db.get_value("Healthcare Practitioner", practitioner, ["full_name", "status", "license_expiry_date", "registration_expiry"], as_dict=True)
    if not row:
        return _("The practitioner record does not exist.")
    name = row.full_name or practitioner
    if row.status and row.status != "Active":
        return _("{0} is {1} and cannot sign clinical documents.").format(name, row.status)
    today = getdate(nowdate())
    for field, label in (("license_expiry_date", _("licence")), ("registration_expiry", _("registration"))):
        if row.get(field) and getdate(row.get(field)) < today:
            return _("{0}'s {1} expired on {2}. Renew it on their practitioner record before they sign.").format(name, label, row.get(field))
    return None


def require_valid_licence(practitioner):
    problem = licence_problem(practitioner)
    if problem:
        host.throw(problem, title=_("Licence"))


# ---- date and time helpers for events recorded as a date plus separate clock times ------------------------------------
def at(date, time, after=None):
    """A datetime from a date and a clock time. When `after` is given and the result would be earlier than it, the event is taken to be on the next day
    (an event that runs past midnight is entered with the same date and a smaller clock time)."""
    from datetime import timedelta

    if not (date and time):
        return None
    moment = get_datetime(f"{getdate(date)} {time}")
    if after is not None and moment < get_datetime(after):
        moment += timedelta(days=1)
    return moment


def minutes_between(start, end, ndigits=1):
    """Minutes from start to end (None if either is missing). Negative when end is before start."""
    if not (start and end):
        return None
    return round((get_datetime(end) - get_datetime(start)).total_seconds() / 60, ndigits)


SERIOUS_INTERACTIONS = ("Major", "Contraindicated")


def interaction_hits(patient, medications, exclude=None) -> list:
    """Interactions between `medications` and what else the patient is on. Returns [(severity, text)], most serious first.

    `exclude` is the (doctype, name) of the document being checked, so it is not compared with itself. Interactions are symmetric: a pair is found whichever drug's record lists it."""
    mine = [m for m in dict.fromkeys(medications or []) if m]
    if not mine:
        return []
    others = {}
    for o in host.get_all("Medication Order", filters={"patient": patient, "order_status": ["in", ["Pending", "Verified", "Dispensed", "Administered", "On Hold"]]}, fields=["name", "medication"]):
        if exclude != ("Medication Order", o.name) and o.medication:
            others.setdefault(o.medication, f"active order {o.name}")
    today = nowdate()
    for rx in host.get_all("Prescription", filters={"patient": patient, "docstatus": 1, "valid_until": [">=", today], "status": ["!=", "Cancelled"]}, fields=["name"]):
        if exclude == ("Prescription", rx.name):
            continue
        for it in host.get_all("Consultation Prescription Item", filters={"parent": rx.name, "parenttype": "Prescription"}, fields=["medication"]):
            if it.medication:
                others.setdefault(it.medication, f"prescription {rx.name}")
    pool = set(mine) | set(others)
    rows = host.get_all("Medication Interaction", filters={"parent": ["in", list(pool)], "parenttype": "Healthcare Medication"}, fields=["parent", "interacting_medication", "severity", "description"])
    rank = {"Contraindicated": 0, "Major": 1, "Moderate": 2, "Minor": 3}
    found, seen = [], set()
    for r in rows:
        a, b = r.parent, r.interacting_medication
        if a not in pool or b not in pool or a == b:
            continue
        if not (a in mine or b in mine):
            continue                                            # two other drugs of the patient: not this document's concern
        key = frozenset((a, b))
        if key in seen:
            continue
        seen.add(key)
        where = "written together" if (a in mine and b in mine) else others.get(b if a in mine else a, "")
        label = lambda m: host.db.get_value("Healthcare Medication", m, "medication_name") or m
        found.append((r.severity, f"{label(a)} + {label(b)} ({where}): {r.severity}. {r.description or ''}".strip()))
    found.sort(key=lambda x: rank.get(x[0], 9))
    return found


def _number(text):
    """First number in a text such as '500 mg' or '2.5ml' -> (number, unit text) or (None, '')."""
    import re as _r

    m = _r.search(r"(\d+(?:[.,]\d+)?)\s*([A-Za-z\u00b5%]*)", str(text or ""))
    return (float(m.group(1).replace(",", ".")), m.group(2).lower()) if m else (None, "")


def dose_problems(patient, row, per_day=None) -> list:
    """Why this prescription row breaches the limits on its medication (empty list when it does not or cannot be told).

    A dose written as a number of tablets or capsules cannot be compared with a limit in milligrams, so only a dose written in the limit's own unit is checked."""
    med = host.db.get_value("Healthcare Medication", row.medication, ["medication_name", "max_single_dose", "dose_units", "maximum_daily_dose", "minimum_age", "minimum_weight"], as_dict=True)
    if not med:
        return []
    name = med.medication_name or row.medication
    out = []
    amount, unit = _number(row.dosage)
    limit_unit = (med.dose_units or "").strip().lower()
    comparable = amount is not None and (not limit_unit or unit == limit_unit)
    if comparable and flt(med.max_single_dose) and amount > flt(med.max_single_dose):
        out.append(_("{0}: {1} {2} is above the single-dose limit of {3} {2}.").format(name, amount, unit or limit_unit, flt(med.max_single_dose)))
    daily_limit, daily_unit = _number(med.maximum_daily_dose)
    if comparable and daily_limit and per_day and (not daily_unit or daily_unit == unit) and amount * per_day > daily_limit:
        out.append(_("{0}: {1} doses of {2} {3} a day is {4} {3}, above the daily limit of {5} {3}.").format(name, per_day, amount, unit, round(amount * per_day, 2), daily_limit))
    info = host.db.get_value("Healthcare Patient", patient, ["date_of_birth", "weight"], as_dict=True)
    if info:
        if cint(med.minimum_age) and info.date_of_birth and date_diff(nowdate(), getdate(info.date_of_birth)) / 365.25 < cint(med.minimum_age):
            out.append(_("{0}: the patient is younger than the minimum age of {1} years.").format(name, cint(med.minimum_age)))
        if flt(med.minimum_weight) and flt(info.weight) and flt(info.weight) < flt(med.minimum_weight):
            out.append(_("{0}: the patient weighs {1} kg, under the minimum of {2} kg.").format(name, flt(info.weight), flt(med.minimum_weight)))
    return out
