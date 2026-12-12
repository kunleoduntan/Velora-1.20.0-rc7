"""Rules for patient records as pure functions: care-plan goals and review timing, consent completeness and expiry, vaccine dose checks."""
from datetime import timedelta

# ---------------------------------------------------------------------------------------------------------- care plans
REVIEW_DAYS = {"Weekly": 7, "Bi-Weekly": 14, "Monthly": 30, "Quarterly": 90}
SETTLED = ("Achieved", "Not Achieved", "Revised")


def num(v):
    try:
        return None if v in (None, "") else float(v)
    except (TypeError, ValueError):
        return None


def goal_progress(baseline, current, target):
    """0-100 progress of a measurable goal from where it started to where it should end (works for 'raise to 90' and 'lower to 130' alike).
    With no baseline it assumes the value should rise toward the target. None when it cannot be measured."""
    b, c, t = num(baseline), num(current), num(target)
    if c is None or t is None:
        return None
    if b is None:
        return 100.0 if t == 0 and c == 0 else max(0.0, min(100.0, c / t * 100)) if t else None
    if t == b:
        return 100.0 if c == t else 0.0
    return round(max(0.0, min(100.0, (c - b) / (t - b) * 100)), 1)


def goal_status(progress, current_status, target_date, today):
    """A goal reaching 100% is Achieved; a goal past its date that is not achieved is Not Achieved; an untouched goal is Not Started. A person can still mark Revised."""
    if current_status == "Revised":
        return "Revised"
    if progress is not None and progress >= 100:
        return "Achieved"
    if target_date and target_date < today:
        return "Not Achieved" if current_status != "Achieved" else "Achieved"
    if progress is not None and progress > 0 or current_status == "In Progress":
        return "In Progress"
    return current_status or "Not Started"


def plan_summary(goals):
    """(percent of goals achieved, average progress) over goals that are still live (a Revised goal no longer counts)."""
    live = [g for g in goals if g.get("status") != "Revised"]
    if not live:
        return 0.0, 0.0
    achieved = sum(1 for g in live if g.get("status") == "Achieved")
    average = sum(float(g.get("progress") or 0) for g in live) / len(live)
    return round(achieved / len(live) * 100, 1), round(average, 1)


def progress_status(elapsed_days, total_days, average_progress):
    """On track against the time that has passed (a plan with no end date is judged on progress alone)."""
    if not total_days or total_days <= 0:
        return "On Track" if average_progress >= 25 else "Not Progressing" if elapsed_days > 60 else "On Track"
    expected = min(100.0, max(0.0, elapsed_days / total_days * 100))
    if average_progress >= expected + 15:
        return "Ahead of Schedule"
    if average_progress >= expected - 15:
        return "On Track"
    return "Not Progressing" if (average_progress < 5 and expected > 25) else "Behind Schedule"


def next_review(from_date, frequency):
    days = REVIEW_DAYS.get(frequency)
    return from_date + timedelta(days=days) if days else None


# ---------------------------------------------------------------------------------------------------------- consent
INFORMED_TYPES = ("Informed Consent", "Surgical Consent", "Anesthesia Consent", "Blood Transfusion Consent", "Research Consent", "Treatment Consent")
VALIDITY_TYPES = ("Informed Consent", "Surgical Consent", "Anesthesia Consent", "Blood Transfusion Consent", "Treatment Consent")  # these lapse; a general admission or release does not


def informed_consent_gaps(c):
    """What has not been done for the consent to be INFORMED: the explanation, the patient's understanding, and the chance to ask."""
    checks = (("risks_explained", "the risks were explained"), ("benefits_explained", "the benefits were explained"), ("alternatives_explained", "the alternatives were explained"),
        ("patient_understanding_confirmed", "the patient's understanding was confirmed"), ("questions_answered", "their questions were answered"))
    return [label for field, label in checks if not c.get(field)]


def consent_expiry(consent_date, consent_type, validity_days):
    return consent_date + timedelta(days=int(validity_days)) if (consent_date and consent_type in VALIDITY_TYPES and validity_days) else None


def needs_substitute(age_years, reason=None):
    """True when someone other than the patient must consent: under 18, or a stated reason (incapacity, unconscious)."""
    return bool(reason) or (age_years is not None and age_years < 18)


# ---------------------------------------------------------------------------------------------------------- vaccines
def dose_issues(*, dose_number, total_doses, previous_doses, age_weeks=None, minimum_age_weeks=None, days_since_previous=None, minimum_interval_days=None):
    """(blocks, warnings) for giving a dose. A duplicate or impossible dose number is refused; a skipped dose, too young or too soon is a warning for the clinician to weigh."""
    blocks, warnings = [], []
    if dose_number is None or dose_number < 1:
        blocks.append("The dose number must be 1 or more.")
    elif total_doses and dose_number > total_doses:
        blocks.append(f"Dose {dose_number} is beyond the {total_doses} in this series.")
    if dose_number in set(previous_doses or ()):
        blocks.append(f"Dose {dose_number} has already been given.")
    elif dose_number and dose_number > 1 and (dose_number - 1) not in set(previous_doses or ()):
        warnings.append(f"Dose {dose_number - 1} is not on record: this dose follows a missed or unrecorded one.")
    if minimum_age_weeks and age_weeks is not None and age_weeks < minimum_age_weeks:
        warnings.append(f"The patient is {age_weeks:.0f} weeks old; the minimum age for this vaccine is {minimum_age_weeks} weeks.")
    if minimum_interval_days and days_since_previous is not None and days_since_previous < minimum_interval_days:
        warnings.append(f"Only {days_since_previous} days since the last dose; the minimum interval is {minimum_interval_days} days.")
    return blocks, warnings
