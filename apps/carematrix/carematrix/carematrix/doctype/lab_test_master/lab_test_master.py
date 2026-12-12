# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Lab Test Master: the test catalogue (single tests and panels, their parameters, pricing and turnaround)."""


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import make_autoname
from carematrix.host import cint, cstr, flt


class LabTestMaster(Document):
    def before_naming(self):
        if not self.test_code:
            self.test_code = make_autoname("LT-.YYYY.-.#####")

    def validate(self):
        self.test_code = cstr(self.test_code).upper().strip()
        self.validate_unique_loinc()
        self.validate_pricing()
        self.validate_parameters()
        self.validate_panel()
        self.calculate_turnaround()
        self.primary_specimen = self.sample_type
        self.parameter_count = len(self.test_parameters or [])
        self.panel_component_count = len(self.panel_components or [])
        self.is_panel = 1 if self.panel_component_count else 0

    def on_update(self):
        pass

    def validate_unique_loinc(self):
        if not self.loinc_code:
            return
        self.loinc_code = cstr(self.loinc_code).upper().strip()
        other = host.db.get_value("Lab Test Master", {"loinc_code": self.loinc_code, "name": ["!=", self.name or ""]}, "name")
        if other:
            host.throw(_("LOINC code {0} is already assigned to {1}.").format(self.loinc_code, other))

    def validate_pricing(self):
        if flt(self.standard_rate) < 0 or flt(self.cost_price) < 0:
            host.throw(_("Prices cannot be negative."))
        self.profit_margin = round((flt(self.standard_rate) - flt(self.cost_price)) / flt(self.standard_rate) * 100, 2) if flt(self.standard_rate) and flt(self.cost_price) else 0

    def validate_parameters(self):
        """Normal and critical limits must be in a sensible order, or results will be mis-flagged."""
        for p in self.test_parameters or []:
            if p.data_type not in (None, "", "Numeric"):
                continue
            pairs = [("critical_low", "low_normal"), ("low_normal", "high_normal"), ("high_normal", "critical_high")]
            vals = {k: p.get(k) for k in ("critical_low", "low_normal", "high_normal", "critical_high")}
            for lo, hi in pairs:
                if vals[lo] not in (None, "") and vals[hi] not in (None, "") and flt(vals[lo]) > flt(vals[hi]):
                    host.throw(_("{0}: {1} cannot be greater than {2}.").format(p.parameter_name, host.label(self.doctype, lo) if self.meta.get_field(lo) is not None else lo, hi))

    def validate_panel(self):
        seen = set()
        for c in self.panel_components or []:
            if c.component_test == self.name:
                host.throw(_("A panel cannot contain itself."))
            if c.component_test in seen:
                host.throw(_("{0} appears twice in this panel.").format(c.component_test))
            seen.add(c.component_test)
            if host.db.get_value("Lab Test Master", c.component_test, "is_panel"):
                host.throw(_("{0} is itself a panel. Panels cannot be nested; list its tests directly.").format(c.component_test))

    def calculate_turnaround(self):
        total = cint(self.turnaround_minutes) + cint(self.turnaround_hours) * 60
        self.total_turnaround_minutes = total
        self.turnaround_display = (f"{total // 60}h {total % 60}m" if total >= 60 else f"{total} min") if total else ""

    def before_delete(self):
        if host.db.exists("Consultation Lab Test Item", {"lab_test": self.name, "parenttype": "Lab Test Request"}):
            host.throw(_("Cannot delete {0}: it has been ordered. Deactivate it instead.").format(self.test_name))


CATALOG_FIELDS = ["name", "test_code", "test_name", "department", "test_category", "standard_rate as test_price", "primary_specimen", "turnaround_display", "is_panel", "parameter_count", "requires_fasting", "loinc_code"]


@host.whitelist()
def search_tests(query, department=None, specimen=None):
    filters = {"is_active": 1}
    if department:
        filters["department"] = department
    if specimen:
        filters["sample_type"] = specimen
    like = f"%{query}%"
    return host.get_list(
        "Lab Test Master",
        filters=filters,
        or_filters=[["test_name", "like", like], ["test_code", "like", like], ["loinc_code", "like", like]],
        fields=CATALOG_FIELDS,
        order_by="test_name asc",
        limit_page_length=20,
    )


@host.whitelist()
def get_test_catalog(department=None):
    filters = {"is_active": 1}
    if department:
        filters["department"] = department
    return host.get_list("Lab Test Master", filters=filters, fields=CATALOG_FIELDS, order_by="department asc, test_name asc")


@host.whitelist()
def get_panel_components(test_name):
    host.has_permission("Lab Test Master", "read", test_name, throw=True)
    doc = host.get_doc("Lab Test Master", test_name)
    out = []
    for c in doc.panel_components or []:
        row = host.db.get_value("Lab Test Master", c.component_test, ["test_name", "test_code", "standard_rate as test_price", "primary_specimen"], as_dict=True)
        if row:
            out.append(row)
    return out
