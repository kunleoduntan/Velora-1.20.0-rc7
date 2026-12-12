# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Clinical Examination Template: ready-made wording for each part of an examination."""

from carematrix import host
from carematrix.base import CareDocument as Document
from carematrix.host import strip_html

SECTIONS = {
    "general_appearance_template": "General appearance", "vital_signs_template": "Vital signs", "cardiovascular_examination": "Cardiovascular", "respiratory_examination": "Respiratory",
    "abdominal_examination": "Abdomen", "neurological_examination": "Neurological", "musculoskeletal_examination": "Musculoskeletal", "ent_examination": "ENT", "skin_examination": "Skin",
    "special_tests_template": "Special tests",
}


def filled_sections(doc):
    return [{"section_name": label, "text": doc.get(field)} for field, label in SECTIONS.items() if strip_html(doc.get(field) or "").strip()]


class ClinicalExaminationTemplate(Document):
    def validate(self):
        self.section_count = len(filled_sections(self))


@host.whitelist()
def get_templates_by_specialty(specialty=None):
    host.has_permission("Clinical Examination Template", "read", throw=True)
    filters = {"is_active": 1}
    if specialty:
        filters["specialty"] = specialty
    return host.get_list("Clinical Examination Template", filters=filters, fields=["name", "template_name", "specialty as applicable_specialty", "section_count"])


@host.whitelist()
def apply_examination_template(template_name):
    host.has_permission("Clinical Examination Template", "read", throw=True)
    doc = host.get_doc("Clinical Examination Template", template_name)
    host.db.set_value("Clinical Examination Template", template_name, "use_count", (doc.use_count or 0) + 1, update_modified=False)
    return {"template_name": doc.template_name, "sections": filled_sections(doc)}
