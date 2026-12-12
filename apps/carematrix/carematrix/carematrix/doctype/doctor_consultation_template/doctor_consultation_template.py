# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Doctor Consultation Template: pre-filled wording for the parts of a consultation note, per practitioner or specialty."""


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import strip_html

# template field -> field on Medical Consultation it fills
FILLS = {
    "chief_complaint_template": "chief_complaint", "hpi_template": "history_of_present_illness", "physical_examination_template": "general_examination",
    "clinical_impression_template": "clinical_impression", "treatment_plan_template": "treatment_plan", "patient_instructions_template": "patient_instructions",
    "lifestyle_advice_template": "lifestyle_modifications", "consultation_notes_template": "consultation_notes", "follow_up_template": "follow_up_instructions",
}


class DoctorConsultationTemplate(Document):
    def validate(self):
        self.section_count = sum(1 for f in FILLS if strip_html(self.get(f) or "").strip())
        if self.is_default:
            clash = host.db.exists("Doctor Consultation Template", {"is_default": 1, "practitioner": self.practitioner or "", "specialty": self.specialty or "", "name": ["!=", self.name or ""]})
            if clash:
                host.throw(_("{0} is already the default for this practitioner and specialty.").format(clash))

    def before_delete(self):
        in_use = host.db.count("Medical Consultation", {"consultation_template": self.name})
        if in_use:
            host.throw(_("This template was used in {0} consultation(s). Deactivate it instead of deleting it.").format(in_use))


@host.whitelist()
def get_templates_for_practitioner(practitioner):
    """Templates this practitioner may use: their own, their specialty's, and the general ones."""
    host.has_permission("Doctor Consultation Template", "read", throw=True)
    specialty = host.db.get_value("Healthcare Practitioner", practitioner, "primary_specialty")
    rows = host.get_list("Doctor Consultation Template", filters={"is_active": 1}, fields=["name", "template_name", "specialty", "template_category", "section_count", "practitioner", "is_default"], order_by="template_name")
    usable = [r for r in rows if r.practitioner == practitioner or (not r.practitioner and (not r.specialty or r.specialty == specialty))]
    for r in usable:  # the names the form script has always used
        r["applicable_specialty"], r["template_type"] = r.specialty, r.template_category
    return usable


@host.whitelist()
def apply_consultation_template(template_name):
    """The text each template section would put on a consultation, keyed by the consultation's own field names."""
    host.has_permission("Doctor Consultation Template", "read", throw=True)
    doc = host.get_doc("Doctor Consultation Template", template_name)
    return {"fields": {target: doc.get(source) for source, target in FILLS.items() if strip_html(doc.get(source) or "").strip()}, "template": template_name}
