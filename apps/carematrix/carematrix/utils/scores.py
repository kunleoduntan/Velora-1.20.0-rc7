"""Clinical scores and rules used by the emergency, critical-care and nursing records.

Everything here is a pure function of numbers: no database, no Frappe. Scores are DECISION SUPPORT: they flag, they never decide or block.
Each is the published scale; where a scale needs data the record does not hold, the approximation is stated beside it.
"""
import math

# ---------------------------------------------------------------------------------------------------------------- helpers
def num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def parse_bp(text):
    """'120/80' -> (120, 80); anything else -> (None, None)."""
    try:
        sys_, dia = str(text).replace(" ", "").split("/")
        return int(float(sys_)), int(float(dia))
    except (ValueError, AttributeError):
        return None, None


def map_from_bp(systolic, diastolic):
    s, d = num(systolic), num(diastolic)
    return round(d + (s - d) / 3) if s and d else None


def shock_index(heart_rate, systolic):
    hr, sbp = num(heart_rate), num(systolic)
    if not (hr and sbp):
        return None, ""
    si = round(hr / sbp, 2)
    band = "Severe shock likely" if si >= 1.4 else "Shock likely" if si >= 1.0 else "Borderline" if si >= 0.7 else "Normal"
    return si, band


# ------------------------------------------------------------------------------------------------------------------ NEWS2
def news2(resp_rate=None, spo2=None, on_oxygen=False, systolic=None, pulse=None, avpu="Alert", temperature=None):
    """Royal College of Physicians NEWS2 (SpO2 scale 1). Returns (score, risk, action, any_single_red_parameter). Missing readings score 0 and are listed."""
    rr, o2, sbp, hr, t = num(resp_rate), num(spo2), num(systolic), num(pulse), num(temperature)
    parts = {}
    if rr is not None:
        parts["resp"] = 3 if rr <= 8 else 1 if rr <= 11 else 0 if rr <= 20 else 2 if rr <= 24 else 3
    if o2 is not None:
        parts["spo2"] = 3 if o2 <= 91 else 2 if o2 <= 93 else 1 if o2 <= 95 else 0
    parts["oxygen"] = 2 if on_oxygen else 0
    if sbp is not None:
        parts["sbp"] = 3 if sbp <= 90 else 2 if sbp <= 100 else 1 if sbp <= 110 else 0 if sbp <= 219 else 3
    if hr is not None:
        parts["pulse"] = 3 if hr <= 40 else 1 if hr <= 50 else 0 if hr <= 90 else 1 if hr <= 110 else 2 if hr <= 130 else 3
    parts["consciousness"] = 0 if (avpu or "Alert") == "Alert" else 3
    if t is not None:
        parts["temp"] = 3 if t <= 35.0 else 1 if t <= 36.0 else 0 if t <= 38.0 else 1 if t <= 39.0 else 2
    total, red = sum(parts.values()), any(v == 3 for v in parts.values())
    if total >= 7:
        risk, action = "High", "Emergency response: immediate clinical assessment, consider critical care"
    elif total >= 5:
        risk, action = "Medium", "Urgent response: review by a clinician competent in acute illness"
    elif red:
        risk, action = "Low-Medium", "Urgent ward-based review: a single parameter scores 3"
    else:
        risk, action = "Low", "Routine monitoring"
    return total, risk, action, red


# ------------------------------------------------------------------------------------------------------------------- MEWS
def mews(resp_rate=None, pulse=None, systolic=None, temperature=None, avpu="Alert"):
    """Modified Early Warning Score (Subbe 2001). Returns (score, level)."""
    rr, hr, sbp, t = num(resp_rate), num(pulse), num(systolic), num(temperature)
    score = 0
    if sbp is not None:
        score += 3 if sbp <= 70 else 2 if sbp <= 80 else 1 if sbp <= 100 else 0 if sbp <= 199 else 2
    if hr is not None:
        score += 2 if hr <= 40 else 1 if hr <= 50 else 0 if hr <= 100 else 1 if hr <= 110 else 2 if hr <= 129 else 3
    if rr is not None:
        score += 2 if rr < 9 else 0 if rr <= 14 else 1 if rr <= 20 else 2 if rr <= 29 else 3
    if t is not None:
        score += 2 if t < 35 else 0 if t < 38.5 else 2
    score += {"Alert": 0, "Voice": 1, "Pain": 2, "Unresponsive": 3}.get(avpu or "Alert", 0)
    return score, ("Critical" if score >= 7 else "High" if score >= 5 else "Medium" if score >= 3 else "Low")


# --------------------------------------------------------------------------------------------------------------- paediatric
def pews(heart_rate=None, resp_rate=None, spo2=None):
    """A simplified paediatric early-warning score (heart rate, respiratory rate, oxygen saturation). Returns (score, risk). Screening only."""
    hr, rr, o2 = num(heart_rate), num(resp_rate), num(spo2)
    score = 0
    if hr:
        score += 0 if hr < 100 else 1 if hr < 120 else 2 if hr < 150 else 3
    if rr:
        score += 0 if rr < 20 else 1 if rr < 30 else 2 if rr < 40 else 3
    if o2:
        score += 0 if o2 >= 95 else 1 if o2 >= 90 else 2 if o2 >= 85 else 3
    return score, ("High" if score >= 7 else "Medium" if score >= 4 else "Low")


# --------------------------------------------------------------------------------------------------------------------- triage
CATEGORIES = ["Resuscitation (Red)", "Emergent (Orange)", "Urgent (Yellow)", "Less Urgent (Green)", "Non-Urgent (Blue)"]
CATEGORY_RANK = {c: i for i, c in enumerate(CATEGORIES)}  # 0 is the most urgent
CATEGORY_COLOUR = dict(zip(CATEGORIES, ["Red", "Orange", "Yellow", "Green", "Blue"]))
CATEGORY_WAIT_MINUTES = dict(zip(CATEGORIES, [0, 10, 60, 120, 240]))  # target time to be seen by a clinician
CATEGORY_REASSESS_MINUTES = dict(zip(CATEGORIES, [0, 15, 30, 60, 120]))
CATEGORY_LEVEL = dict(zip(CATEGORIES, [1, 2, 3, 4, 5]))  # the 5-level scale (ESI-style numbering)


def suggest_category(*, cardiac_arrest=False, respiratory_arrest=False, airway=None, breathing=None, circulation=None, gcs=None, spo2=None, systolic=None, pulse=None, resp_rate=None,
        temperature=None, pain=None, chest_pain=False, stroke_symptoms=False, altered_consciousness=False, moderate_bleeding=False, persistent_vomiting=False):
    """A SUGGESTED triage category with the reasons. The triage nurse decides; this exists so a worrying sign is never overlooked.
    Returns (category, [reasons])."""
    reasons, level = [], 5  # level 1 = most urgent

    def bump(new_level, reason):
        nonlocal level
        reasons.append(reason)
        level = min(level, new_level)

    gcs, o2, sbp, hr, rr, t, pain = num(gcs), num(spo2), num(systolic), num(pulse), num(resp_rate), num(temperature), num(pain)
    if cardiac_arrest:
        bump(1, "Cardiac arrest")
    if respiratory_arrest:
        bump(1, "Respiratory arrest")
    if airway == "Obstructed":
        bump(1, "Airway obstructed")
    elif airway == "Compromised":
        bump(2, "Airway compromised")
    if breathing == "Respiratory Failure":
        bump(1, "Respiratory failure")
    elif breathing == "Respiratory Distress":
        bump(2, "Respiratory distress")
    elif breathing == "Labored":
        bump(3, "Laboured breathing")
    if circulation == "Shock":
        bump(1, "Signs of shock")
    elif circulation == "Hypotension":
        bump(2, "Hypotension")
    if gcs is not None and gcs <= 8:
        bump(1, f"GCS {gcs:g}")
    elif gcs is not None and gcs <= 12:
        bump(2, f"GCS {gcs:g}")
    if o2 is not None and o2 < 85:
        bump(1, f"SpO2 {o2:g}%")
    elif o2 is not None and o2 < 92:
        bump(2, f"SpO2 {o2:g}%")
    if sbp is not None and sbp < 80:
        bump(1, f"Systolic BP {sbp:g}")
    elif sbp is not None and sbp < 90:
        bump(2, f"Systolic BP {sbp:g}")
    if hr is not None and (hr > 150 or hr < 40):
        bump(2, f"Pulse {hr:g}")
    elif hr is not None and hr > 120:
        bump(3, f"Pulse {hr:g}")
    if rr is not None and (rr > 35 or rr < 8):
        bump(1, f"Respiratory rate {rr:g}")
    elif rr is not None and (rr > 29):
        bump(2, f"Respiratory rate {rr:g}")
    if shock_index(hr, sbp)[0] and shock_index(hr, sbp)[0] >= 1.0:
        bump(2, "Shock index 1.0 or more")
    if t is not None and t >= 40:
        bump(2, f"Temperature {t:g}")
    elif t is not None and t >= 38.5:
        bump(3, f"Temperature {t:g}")
    if stroke_symptoms:
        bump(2, "Stroke symptoms")
    if chest_pain:
        bump(2, "Chest pain")
    if altered_consciousness:
        bump(2, "Altered consciousness")
    if moderate_bleeding:
        bump(3, "Bleeding")
    if pain is not None and pain >= 7:
        bump(3, f"Severe pain ({pain:g}/10)")
    if persistent_vomiting:
        bump(4, "Persistent vomiting")
    if not reasons and any(v is not None for v in (o2, sbp, hr, rr, t)):
        level = 4
    return CATEGORIES[level - 1], reasons


def undertriaged(chosen, suggested):
    """True when the nurse chose a LESS urgent category than the suggestion."""
    return CATEGORY_RANK.get(chosen, 9) > CATEGORY_RANK.get(suggested, 9)


# ------------------------------------------------------------------------------------------------------------------ GCS / AVPU
def gcs_severity(total):
    t = num(total)
    return "" if t is None else "Severe (GCS 8 or less)" if t <= 8 else "Moderate (GCS 9-12)" if t <= 12 else "Mild (GCS 13-15)"


# -------------------------------------------------------------------------------------------------------------------- trauma
def rts_coded(gcs, systolic, resp_rate):
    """Revised Trauma Score coded values (GCS, SBP, RR) and the weighted RTS."""
    g, s, r = num(gcs), num(systolic), num(resp_rate)
    cg = None if g is None else 4 if g >= 13 else 3 if g >= 9 else 2 if g >= 6 else 1 if g >= 4 else 0
    cs = None if s is None else 4 if s > 89 else 3 if s >= 76 else 2 if s >= 50 else 1 if s >= 1 else 0
    cr = None if r is None else 4 if 10 <= r <= 29 else 3 if r > 29 else 2 if r >= 6 else 1 if r >= 1 else 0
    if None in (cg, cs, cr):
        return cg, cs, cr, None
    return cg, cs, cr, round(0.9368 * cg + 0.7326 * cs + 0.2908 * cr, 4)


def iss(ais_by_region):
    """Injury Severity Score: the sum of squares of the highest AIS in the three most injured body regions. Any AIS 6 makes it 75."""
    values = sorted((int(v) for v in ais_by_region.values() if v), reverse=True)
    if not values:
        return None
    if values[0] >= 6:
        return 75
    return sum(v * v for v in values[:3])


def iss_severity(score):
    return "" if score is None else "Minor (ISS under 9)" if score < 9 else "Moderate (ISS 9-15)" if score < 16 else "Severe (ISS 16-24)" if score < 25 else "Critical (ISS 25 or more)"


# TRISS, Major Trauma Outcome Study coefficients: b0 + b1*RTS + b2*ISS + b3*(age >= 55)
TRISS = {"blunt": (-0.4499, 0.8085, -0.0835, -1.7430), "penetrating": (-2.5355, 0.9934, -0.0651, -1.1360)}


def triss_ps(rts, iss_score, age, penetrating):
    """Probability of survival (0-1), or None without all inputs. A registry and audit tool, not a bedside decision."""
    if rts is None or iss_score is None or age is None:
        return None
    b0, b1, b2, b3 = TRISS["penetrating" if penetrating else "blunt"]
    b = b0 + b1 * rts + b2 * iss_score + b3 * (1 if age >= 55 else 0)
    return round(1 / (1 + math.exp(-b)), 4)


# ---------------------------------------------------------------------------------------------------------------- critical care
def ideal_body_weight(height_cm, female):
    h = num(height_cm)
    return None if not h else round((45.5 if female else 50.0) + 0.91 * (h - 152.4), 1)


def sofa(*, pao2_fio2=None, resp_support=False, platelets=None, bilirubin_mgdl=None, map_=None, on_vasopressors=False, high_dose_vasopressors=False, gcs=None, creatinine_mgdl=None, urine_ml_24h=None):
    """SOFA total and per-organ scores. A component with no data scores 0 and is reported as missing.
    Approximation: the record has no vasopressor doses, so 'on vasopressors' scores 3 and 'high dose' scores 4 (the standard also has 2 for low-dose dopamine / dobutamine)."""
    c, missing = {}, []
    pf = num(pao2_fio2)
    if pf is None:
        missing.append("respiratory")
    else:
        c["respiratory"] = 4 if (pf < 100 and resp_support) else 3 if (pf < 200 and resp_support) else 2 if pf < 300 else 1 if pf < 400 else 0
    p = num(platelets)
    if p is None:
        missing.append("coagulation")
    else:
        c["coagulation"] = 4 if p < 20 else 3 if p < 50 else 2 if p < 100 else 1 if p < 150 else 0
    b = num(bilirubin_mgdl)
    if b is None:
        missing.append("liver")
    else:
        c["liver"] = 4 if b >= 12 else 3 if b >= 6 else 2 if b >= 2 else 1 if b >= 1.2 else 0
    m = num(map_)
    if high_dose_vasopressors:
        c["cardiovascular"] = 4
    elif on_vasopressors:
        c["cardiovascular"] = 3
    elif m is None:
        missing.append("cardiovascular")
    else:
        c["cardiovascular"] = 1 if m < 70 else 0
    g = num(gcs)
    if g is None:
        missing.append("neurological")
    else:
        c["neurological"] = 4 if g < 6 else 3 if g <= 9 else 2 if g <= 12 else 1 if g <= 14 else 0
    cr, uo = num(creatinine_mgdl), num(urine_ml_24h)
    if cr is None and uo is None:
        missing.append("renal")
    else:
        score = 0 if cr is None else 4 if cr >= 5.0 else 3 if cr >= 3.5 else 2 if cr >= 2.0 else 1 if cr >= 1.2 else 0
        if uo is not None:
            score = max(score, 4 if uo < 200 else 3 if uo < 500 else 0)
        c["renal"] = score
    return sum(c.values()), c, missing


def sofa_interpretation(total):
    """Approximate population mortality by SOFA band (Vincent 1998 / Ferreira 2001). Context only, never an individual prediction."""
    return "Approx. mortality under 10%" if total <= 6 else "Approx. mortality 15-20%" if total <= 9 else "Approx. mortality 40-50%" if total <= 12 else "Approx. mortality 50-60%" if total <= 14 else "Approx. mortality over 80%"


def creatinine_mgdl(value, si_units=True):
    v = num(value)
    return None if v is None else (v / 88.4 if si_units else v)


def bilirubin_mgdl(value, si_units=True):
    v = num(value)
    return None if v is None else (v / 17.1 if si_units else v)


# ------------------------------------------------------------------------------------------------------------------ nursing
def morse_score(history_of_falling, secondary_diagnosis, ambulatory_aid, iv_therapy, gait, mental_status):
    """Morse Fall Scale total from its six items."""
    aid = {"Bed rest / nurse assist": 0, "None": 0, "Crutches / cane / walker": 15, "Furniture": 30}.get(ambulatory_aid, 0)
    g = {"Normal / bed rest / wheelchair": 0, "Normal": 0, "Weak": 10, "Impaired": 20}.get(gait, 0)
    ms = {"Oriented to own ability": 0, "Forgets limitations": 15}.get(mental_status, 0)
    return (25 if history_of_falling else 0) + (15 if secondary_diagnosis else 0) + aid + (20 if iv_therapy else 0) + g + ms


def morse_level(score):
    return "Low Risk" if score < 25 else "Moderate Risk" if score < 45 else "High Risk"


def braden(sensory, moisture, activity, mobility, nutrition, friction):
    """Braden scale total (6-23) and the pressure-ulcer risk band; None until all six items are scored."""
    items = [num(x) for x in (sensory, moisture, activity, mobility, nutrition, friction)]
    if None in items:
        return None, ""
    total = int(sum(items))
    return total, ("Very High Risk" if total <= 9 else "High Risk" if total <= 12 else "Moderate Risk" if total <= 14 else "Mild Risk" if total <= 18 else "No Risk")


def pain_level(score):
    s = num(score)
    return "" if s is None else "None" if s == 0 else "Mild" if s <= 3 else "Moderate" if s <= 6 else "Severe"
