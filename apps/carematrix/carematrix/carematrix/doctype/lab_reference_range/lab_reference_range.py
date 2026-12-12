# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Lab Reference Range: a normal (or critical) range for one parameter of one test, for a kind of patient (sex, age band, pregnancy).

When a result is entered, the most specific active range that fits the patient is used. Two ranges that would both fit a patient equally well are refused, because
the choice between them would be arbitrary and the abnormal flag could be wrong."""


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import date_diff, flt, nowdate

from carematrix.utils import lab


def _row(doc):
    return {k: doc.get(k) for k in ("gender", "age_from", "age_to", "age_unit", "age_group", "pregnancy_status")}


class LabReferenceRange(Document):
    def validate(self):
        self.test_name = host.db.get_value("Lab Test Master", self.test_master, "test_name") or self.test_name
        self.test_code = host.db.get_value("Lab Test Master", self.test_master, "test_code")
        self.check_values()
        self.check_ages()
        self.display_range = lab.display_range(self.normal_range_low, self.normal_range_high, self.unit)
        self.demographic_descriptor = self.describe()
        self.check_conflicts()

    def check_values(self):
        lo, hi, cl, ch = (lab.num(x) for x in (self.normal_range_low, self.normal_range_high, self.critical_low, self.critical_high))
        if lo is not None and hi is not None and lo >= hi:
            host.throw(_("The low end of the normal range ({0}) must be below the high end ({1}).").format(lo, hi))
        if cl is not None and lo is not None and cl >= lo:
            host.throw(_("The critical low ({0}) must be below the normal low ({1}). Otherwise a normal-looking result is flagged critical.").format(cl, lo))
        if ch is not None and hi is not None and ch <= hi:
            host.throw(_("The critical high ({0}) must be above the normal high ({1}).").format(ch, hi))

    def check_ages(self):
        lo, hi = lab.num(self.age_from), lab.num(self.age_to)
        if lo is not None and lo < 0:
            host.throw(_("An age cannot be negative."))
        if lo is not None and hi is not None and lo >= hi:
            host.throw(_("'Age from' must be less than 'Age to'."))

    def describe(self):
        parts = [self.gender] if self.gender not in (None, "", "All") else []
        if self.age_from is not None and self.age_to:
            parts.append(f"{flt(self.age_from):g}-{flt(self.age_to):g} {(self.age_unit or 'Years').lower()}")
        elif self.age_group not in (None, "", "All Ages", "Custom Range"):
            parts.append(self.age_group)
        if self.pregnancy_status not in (None, "", "All"):
            parts.append(self.pregnancy_status)
        return ", ".join(parts) or "All patients"

    def check_conflicts(self):
        if not self.is_active:
            return
        for other in host.get_all("Lab Reference Range", filters={"test_master": self.test_master, "test_parameter": self.test_parameter or "", "reference_type": self.reference_type, "is_active": 1, "name": ["!=", self.name or ""]},
                fields=["name", "gender", "age_from", "age_to", "age_unit", "age_group", "pregnancy_status"]):
            if lab.ranges_conflict(_row(self), {k: other.get(k) for k in _row(self)}):
                host.throw(_("This overlaps {0} for the same kind of patient, so it would be unclear which applies. Narrow one of them.").format(other.name))


def patient_context(patient, on=None):
    """(gender, age in days, pregnancy state) for choosing a range."""
    p = host.db.get_value("Healthcare Patient", patient, ["gender", "date_of_birth", "is_pregnant", "lmp_date"], as_dict=True) if patient else None
    if not p:
        return None, None, None
    age = date_diff(on or nowdate(), p.date_of_birth) if p.date_of_birth else None
    pregnancy = None
    if p.gender == "Female":
        pregnancy = (lab.trimester(date_diff(on or nowdate(), p.lmp_date) / 7) if (p.is_pregnant and p.lmp_date) else "Pregnant" if p.is_pregnant else "Non-Pregnant")
    return p.gender, age, pregnancy


def best_range(test_master, parameter, patient, reference_type="Normal Range", on=None):
    """The most specific range for this parameter that fits the patient; a range with no parameter named applies to the whole test."""
    gender, age, pregnancy = patient_context(patient, on)
    for name in ([parameter] if parameter else []) + [""]:
        ranges = host.get_all("Lab Reference Range", filters={"test_master": test_master, "test_parameter": name, "reference_type": reference_type, "is_active": 1},
            fields=["name", "gender", "age_from", "age_to", "age_unit", "age_group", "pregnancy_status", "normal_range_low", "normal_range_high", "critical_low", "critical_high", "unit", "display_range", "demographic_descriptor", "reference_source"])
        found = lab.pick_range([dict(r) for r in ranges], gender, age, pregnancy)
        if found:
            return host._dict(found)
    return None


@host.whitelist()
def get_reference_range(test_master, parameter=None, patient=None):
    host.has_permission("Lab Reference Range", "read", throw=True)
    return best_range(test_master, parameter, patient)


@host.whitelist()
def get_all_ranges_for_test(test_master):
    host.has_permission("Lab Reference Range", "read", throw=True)
    return host.get_all("Lab Reference Range", filters={"test_master": test_master, "is_active": 1}, fields=["name", "test_parameter", "gender", "age_from", "age_to", "age_unit", "pregnancy_status", "normal_range_low as low_normal",
        "normal_range_high as high_normal", "critical_low", "critical_high", "unit", "display_range", "demographic_descriptor", "reference_source as source"], order_by="test_parameter asc, gender asc, age_from asc")


@host.whitelist()
def interpret_result(test_master, parameter, value, patient=None):
    """Real-time reading of a value against the range that fits the patient."""
    host.has_permission("Lab Reference Range", "read", throw=True)
    ref = best_range(test_master, parameter, patient)
    if not ref:
        return {"interpretation": "No reference range found", "color": "#6b7280"}
    text = lab.interpret(value, ref.normal_range_low, ref.normal_range_high, ref.critical_low, ref.critical_high)
    return {"interpretation": text or "No limits set", "range": ref.display_range, "applies_to": ref.demographic_descriptor, "color": {"Normal": "#16a34a", "Low": "#d97706", "High": "#d97706", "Critical Low": "#dc2626", "Critical High": "#dc2626"}.get(text, "#6b7280")}
