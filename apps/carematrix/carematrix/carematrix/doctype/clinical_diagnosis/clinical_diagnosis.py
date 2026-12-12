# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Clinical Diagnosis: the diagnosis master (ICD-10 / ICD-11 / SNOMED codes, flags that help the visit and infection control)."""


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import cint


class ClinicalDiagnosis(Document):
    def validate(self):
        self.diagnosis_code = (self.diagnosis_code or "").upper().strip()
        for field in ("icd_10_code", "icd_11_code", "snomed_code"):
            if self.get(field):
                self.set(field, self.get(field).upper().strip())
        if self.icd_10_code and host.db.exists("Clinical Diagnosis", {"icd_10_code": self.icd_10_code, "name": ["!=", self.name or ""]}):
            host.throw(_("ICD-10 code {0} is already used by another diagnosis.").format(self.icd_10_code))
        self.diagnosis_display = f"{self.icd_10_code or self.diagnosis_code} \u2014 {self.diagnosis_name}"
        if cint(self.requires_isolation) and not cint(self.is_infectious):
            host.msgprint(_("A diagnosis that needs isolation is normally infectious. Tick Infectious if that is the case."), alert=True, indicator="orange")


@host.whitelist()
def search_diagnosis(search_term, limit=20):
    host.has_permission("Clinical Diagnosis", "read", throw=True)
    like = f"%{search_term}%"
    return host.get_list(
        "Clinical Diagnosis", filters={"is_active": 1},
        or_filters=[["diagnosis_code", "like", like], ["icd_10_code", "like", like], ["diagnosis_name", "like", like], ["synonyms", "like", like]],
        fields=["name", "icd_10_code as icd_code", "diagnosis_name", "diagnosis_category as icd_category", "diagnosis_display", "is_chronic"],
        order_by="icd_10_code", limit_page_length=min(cint(limit) or 20, 100),
    )


@host.whitelist()
def get_icd_categories():
    host.has_permission("Clinical Diagnosis", "read", throw=True)
    return sorted({c for c in host.get_all("Clinical Diagnosis", pluck="diagnosis_category") if c})
