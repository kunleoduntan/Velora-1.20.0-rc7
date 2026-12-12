"""Child growth: z-scores by the LMS method against a reference table the hospital LOADS (WHO growth standards).

Nothing here contains growth reference numbers. A z-score is only ever calculated from the loaded table, and when the table has no row for the child's age and sex,
the answer is None ("not assessed"), never a guess. Pure functions, no database.
"""
import math

INDICATORS = ("Weight-for-age", "Length/Height-for-age", "BMI-for-age", "Head circumference-for-age")


def normal_cdf(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def percentile(z):
    return None if z is None else round(normal_cdf(z) * 100, 1)


def lms_z(x, L, M, S):
    """Z-score of a measurement x from the reference's L (skew), M (median) and S (variation)."""
    try:
        x, L, M, S = float(x), float(L), float(M), float(S)
    except (TypeError, ValueError):
        return None
    if x <= 0 or M <= 0 or S <= 0:
        return None
    z = math.log(x / M) / S if abs(L) < 1e-9 else ((x / M) ** L - 1) / (L * S)
    return round(z, 2)


def interpolate(rows, age_months):
    """(L, M, S) at an age from a table of (age_months, L, M, S), interpolating between neighbouring ages; None outside the table (never extrapolated)."""
    table = sorted((float(a), float(l), float(m), float(s)) for a, l, m, s in rows)
    if not table or age_months is None or age_months < table[0][0] or age_months > table[-1][0]:
        return None
    for (a0, l0, m0, s0), (a1, l1, m1, s1) in zip(table, table[1:] + [table[-1]]):
        if a0 <= age_months <= a1:
            if a1 == a0:
                return l0, m0, s0
            t = (age_months - a0) / (a1 - a0)
            return l0 + t * (l1 - l0), m0 + t * (m1 - m0), s0 + t * (s1 - s0)
    return None


def age_in_months(dob, on):
    """Age in months with the part-month as a fraction of 30.4375 days (whole calendar months are exact)."""
    months = (on.year - dob.year) * 12 + (on.month - dob.month)
    if on.day < dob.day:
        months -= 1
    anchor_year, anchor_month = divmod(dob.month - 1 + months, 12)
    from datetime import date

    anchor = date(dob.year + anchor_year, anchor_month + 1, min(dob.day, 28 if (anchor_month + 1) == 2 else 30 if (anchor_month + 1) in (4, 6, 9, 11) else 31))
    return round(months + (on - anchor).days / 30.4375, 2)


def weight_class(z):
    return "" if z is None else "Severely Underweight" if z < -3 else "Underweight" if z < -2 else "Weight Above Expected" if z > 2 else "Normal Weight"


def height_class(z):
    return "" if z is None else "Severely Stunted" if z < -3 else "Stunted" if z < -2 else "Tall for Age" if z > 2 else "Normal Height"


def bmi_class(z, age_months):
    """WHO cut-offs: under 5 years (wasting / overweight / obese at +2 / +3); 5 to 19 years (thinness / overweight at +1 / obese at +2)."""
    if z is None:
        return ""
    if age_months is not None and age_months < 60:
        return "Severe Wasting" if z < -3 else "Wasting" if z < -2 else "Obese" if z > 3 else "Overweight" if z > 2 else "Possible Risk of Overweight" if z > 1 else "Normal BMI"
    return "Severe Thinness" if z < -3 else "Thinness" if z < -2 else "Obese" if z > 2 else "Overweight" if z > 1 else "Normal BMI"


def head_class(z):
    return "" if z is None else "Head Small for Age" if z < -2 else "Head Large for Age" if z > 2 else "Normal Head Size"


def velocity_status(prev_z, z, prev_weight=None, weight=None, interval_days=None):
    """Is growth falling off? A drop of a whole z-score between measurements, or (without z-scores) a weight loss over at least a week, is flagged 'Decreased'.
    Returns '' when there is nothing to compare. Deliberately flags only the faltering that matters; it does not guess at 'fast' growth."""
    if prev_z is not None and z is not None:
        return "Decreased" if (z - prev_z) <= -1.0 else "Normal"
    if prev_weight and weight and interval_days and interval_days >= 7:
        return "Decreased" if weight < prev_weight else "Normal"
    return ""
