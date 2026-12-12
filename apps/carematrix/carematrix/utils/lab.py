"""Laboratory rules as pure functions: which reference range fits a patient, how a value is interpreted, Westgard multi-rule QC, and equipment due dates.

No database and no Frappe, so each rule can be tested exhaustively."""
from datetime import timedelta

UNIT_DAYS = {"Days": 1, "Months": 30.4375, "Years": 365.25}
# a range's age group sets sensible default bounds (in days) when no explicit ages are given
AGE_GROUP_DAYS = {"Neonate": (0, 28), "Infant": (28, 365), "Child": (365, 12 * 365), "Adolescent": (12 * 365, 18 * 365), "Adult": (18 * 365, 65 * 365), "Geriatric": (65 * 365, 150 * 365)}


def num(v):
    try:
        return None if v in (None, "") else float(v)
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------------------------------------ reference ranges
def age_bounds_days(r):
    """(from_days, to_days) a range applies to; (None, None) means every age."""
    lo, hi = num(r.get("age_from")), num(r.get("age_to"))
    if lo is None and hi is None:
        return AGE_GROUP_DAYS.get(r.get("age_group"), (None, None))
    unit = UNIT_DAYS.get(r.get("age_unit") or "Years", 365.25)
    return (None if lo is None else lo * unit), (None if hi is None else hi * unit)


def trimester(weeks_pregnant):
    w = num(weeks_pregnant)
    return None if w is None else "Trimester 1" if w < 14 else "Trimester 2" if w < 28 else "Trimester 3"


def range_matches(r, gender, age_days, pregnancy):
    """Does this range apply to a patient of that gender, age (days) and pregnancy state ('Pregnant', 'Trimester 2', 'Non-Pregnant' or None)?"""
    if r.get("gender") not in (None, "", "All") and gender and r["gender"] != gender:
        return False
    lo, hi = age_bounds_days(r)
    if age_days is not None and ((lo is not None and age_days < lo) or (hi is not None and age_days >= hi)):
        return False
    ps = r.get("pregnancy_status")
    if ps not in (None, "", "All"):
        if pregnancy is None:
            return False
        if ps == "Pregnant" and not str(pregnancy).startswith(("Pregnant", "Trimester")):
            return False
        if ps.startswith("Trimester") and ps != pregnancy:
            return False
        if ps == "Non-Pregnant" and pregnancy != "Non-Pregnant":
            return False
    return True


def specificity(r):
    """How tightly a range is aimed at a patient: bigger is more specific (a narrower age band beats a wider one)."""
    score = 0
    if r.get("gender") not in (None, "", "All"):
        score += 4
    if r.get("pregnancy_status") not in (None, "", "All"):
        score += 4
    lo, hi = age_bounds_days(r)
    if lo is not None or hi is not None:
        score += 2 + (1 / (1 + ((hi if hi is not None else 55000) - (lo or 0)) / 365.25))  # narrower band: slightly higher
    return score


def pick_range(ranges, gender, age_days, pregnancy=None):
    """The most specific active range that fits the patient, or None."""
    fitting = [r for r in ranges if range_matches(r, gender, age_days, pregnancy)]
    return max(fitting, key=specificity) if fitting else None


def ranges_conflict(a, b):
    """Two ranges for the same test and parameter conflict when some patient would match both and the choice would be arbitrary.

    Same kind of patient (gender and pregnancy state compatible) AND ages that overlap WITHOUT one containing the other. A narrower band inside a wider one is fine
    (the narrower wins); identical or partly overlapping bands are not."""
    if a.get("gender") not in (None, "", "All") and b.get("gender") not in (None, "", "All") and a["gender"] != b["gender"]:
        return False
    pa, pb = a.get("pregnancy_status") or "All", b.get("pregnancy_status") or "All"
    if pa != pb and "All" not in (pa, pb):
        return False
    if (a.get("gender") in (None, "", "All")) != (b.get("gender") in (None, "", "All")) or pa != pb:
        return False  # one is aimed at a particular sex or pregnancy state and the other is general: the specific one wins, no ambiguity
    (a0, a1), (b0, b1) = age_bounds_days(a), age_bounds_days(b)
    a0, b0, a1, b1 = (a0 or 0), (b0 or 0), (a1 if a1 is not None else 1e9), (b1 if b1 is not None else 1e9)
    if not (a0 < b1 and b0 < a1):
        return False  # no age in common
    a_in_b, b_in_a = (b0 <= a0 and a1 <= b1), (a0 <= b0 and b1 <= a1)
    identical = (a0, a1) == (b0, b1)
    return identical or not (a_in_b or b_in_a)


def interpret(value, low=None, high=None, critical_low=None, critical_high=None):
    """'Critical Low', 'Low', 'Normal', 'High', 'Critical High' (or '' with no limits at all)."""
    v, lo, hi, cl, ch = num(value), num(low), num(high), num(critical_low), num(critical_high)
    if v is None:
        return ""
    if cl is not None and v <= cl:
        return "Critical Low"
    if ch is not None and v >= ch:
        return "Critical High"
    if lo is not None and v < lo:
        return "Low"
    if hi is not None and v > hi:
        return "High"
    return "Normal" if (lo is not None or hi is not None) else ""


def display_range(low, high, unit=None):
    lo, hi = num(low), num(high)
    text = f"{lo:g} - {hi:g}" if (lo is not None and hi is not None) else f"> {lo:g}" if lo is not None else f"< {hi:g}" if hi is not None else "See remarks"
    return f"{text} {unit}".strip() if unit else text


# ------------------------------------------------------------------------------------------------------- Westgard QC
def z_score(value, mean, sd):
    v, m, s = num(value), num(mean), num(sd)
    return None if (v is None or m is None or not s or s <= 0) else round((v - m) / s, 3)


def westgard(z, history=(), other_levels=()):
    """Westgard multi-rule check of one control result.

    z: this result's z-score; history: z-scores of EARLIER runs of the same control, newest first; other_levels: z-scores of OTHER control levels in the same run.
    Returns (status, violations): 'Failed' on any reject rule (1-3s, 2-2s, R-4s, 4-1s, 10x), 'Warning' on 1-2s alone, else 'Passed'."""
    rejects, warns = [], []
    az = abs(z)
    if az > 3:
        rejects.append("1-3s")
    elif az > 2:
        warns.append("1-2s")
    prev = list(history)
    if prev and abs(z) > 2 and abs(prev[0]) > 2 and (z > 0) == (prev[0] > 0):
        rejects.append("2-2s")
    if any((z > 2 and o < -2) or (z < -2 and o > 2) for o in other_levels):
        rejects.append("R-4s")
    last4 = [z] + prev[:3]
    if len(last4) == 4 and (all(x > 1 for x in last4) or all(x < -1 for x in last4)):
        rejects.append("4-1s")
    last10 = [z] + prev[:9]
    if len(last10) == 10 and (all(x > 0 for x in last10) or all(x < 0 for x in last10)):
        rejects.append("10x")
    if rejects:
        return "Failed", rejects + warns
    return ("Warning", warns) if warns else ("Passed", [])


def qc_validity_hours(frequency):
    return {"Every Use": 24, "Daily": 24, "Weekly": 168, "Monthly": 720}.get(frequency or "Daily", 24)


# ----------------------------------------------------------------------------------------------------- equipment dates
def add_period(date, frequency):
    """The next due date after `date` for a service/calibration frequency."""
    from calendar import monthrange

    months = {"Monthly": 1, "Quarterly": 3, "Bi-annually": 6, "Annually": 12}.get(frequency)
    if frequency == "Daily":
        return date + timedelta(days=1)
    if frequency == "Weekly":
        return date + timedelta(days=7)
    if not months:
        return None
    m = date.month - 1 + months
    year, month = date.year + m // 12, m % 12 + 1
    return date.replace(year=year, month=month, day=min(date.day, monthrange(year, month)[1]))


def due_status(next_due, today, warn_days=7):
    """'Overdue', 'Due' (within warn_days) or 'Calibrated' / on schedule."""
    if next_due is None:
        return "Overdue"  # a date that was never set is not a date that is not due
    days = (next_due - today).days
    return "Overdue" if days < 0 else "Due" if days <= warn_days else "Calibrated"


def straight_line(cost, salvage, age_years, life_years):
    """(accumulated depreciation, book value), straight-line over the useful life, never below salvage."""
    cost, salvage = float(cost or 0), float(salvage or 0)
    if not cost or not life_years:
        return 0.0, cost
    accumulated = min(max(cost - salvage, 0) * min(max(age_years, 0) / float(life_years), 1), cost - salvage if cost > salvage else 0)
    return round(accumulated, 2), round(cost - accumulated, 2)
