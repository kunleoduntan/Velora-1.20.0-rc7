# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Radiology Examination: the imaging catalogue (what can be requested, how to prepare, what it costs and the safety flags)."""


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import make_autoname
from carematrix.host import cint, cstr, flt

# DICOM modality codes that use ionising radiation (MR and US do not)
IONISING = {"XR", "CT", "MG", "NM", "PT", "RF", "DX", "CR"}
CATEGORY = {"XR": "Plain X-Ray", "DX": "Plain X-Ray", "CR": "Plain X-Ray", "CT": "CT Scan", "MR": "MRI", "US": "Ultrasound", "MG": "Mammography",
    "NM": "Nuclear Medicine", "PT": "PET Scan", "RF": "Fluoroscopy"}


class RadiologyExamination(Document):
    def before_naming(self):
        if not self.examination_code:
            self.examination_code = make_autoname("REXM-.YYYY.-.#####")

    def validate(self):
        self.examination_code = cstr(self.examination_code).upper().strip()
        self.uses_radiation = 1 if self.modality in IONISING else 0
        if not self.examination_category:
            self.examination_category = CATEGORY.get(self.modality)
        self.validate_dose()
        self.calculate_costing()
        self.calculate_preparation()

    def validate_dose(self):
        if flt(self.radiation_dose_mgy) < 0 or flt(self.dlp_reference_level) < 0:
            host.throw(_("Radiation doses cannot be negative."))
        if self.uses_radiation and not flt(self.radiation_dose_mgy):
            host.msgprint(_("Record the typical dose (mGy) for this ionising examination."), alert=True, indicator="orange")

    def calculate_costing(self):
        self.total_cost = flt(self.overhead_cost) + (flt(self.contrast_agent_cost) if cint(self.contrast_required) else 0)
        rate = flt(self.standard_rate)
        self.profit_margin = round((rate - self.total_cost) / rate * 100, 2) if rate else 0.0

    def calculate_preparation(self):
        total = cint(self.preparation_hours) * 60 + cint(self.preparation_minutes)
        self.preparation_display = (f"{total // 60}h {total % 60}m" if total % 60 else f"{total // 60}h") if total >= 60 else f"{total}m" if total else _("No preparation required")

    def on_update(self):
        pass

    def before_delete(self):
        if host.db.exists("Consultation Radiology Item", {"radiology_exam": self.name, "parenttype": "Radiology Request"}):
            host.throw(_("{0} has been requested before. Deactivate it instead of deleting it.").format(self.examination_name))


CATALOG_FIELDS = [
    "name", "examination_name", "examination_code", "modality", "body_part", "standard_rate as base_price", "examination_duration as duration_minutes",
    "contrast_required as requires_contrast", "preparation_display", "uses_radiation", "requires_referral",
]


@host.whitelist()
def get_examination_catalog(modality=None, body_part=None, search=None):
    filters = {"is_active": 1}
    if modality:
        filters["modality"] = modality
    if body_part:
        filters["body_part"] = body_part
    kw = {}
    if search:
        like = f"%{search}%"
        kw["or_filters"] = [["examination_name", "like", like], ["examination_code", "like", like], ["body_part", "like", like]]
    return host.get_list("Radiology Examination", filters=filters, fields=CATALOG_FIELDS, order_by="modality, examination_name", **kw)


@host.whitelist()
def get_modality_list():
    host.has_permission("Radiology Examination", "read", throw=True)
    return sorted({m for m in host.get_all("Radiology Examination", filters={"is_active": 1}, pluck="modality") if m})
