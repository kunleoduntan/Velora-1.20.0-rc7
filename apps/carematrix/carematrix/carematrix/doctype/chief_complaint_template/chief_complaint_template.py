# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Chief Complaint Template: a starting point for taking a history for a common complaint."""


from carematrix import host
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import now_datetime


class ChiefComplaintTemplate(Document):
    def validate(self):
        self.template_code = (self.template_code or "").upper().strip() or None
        if self.template_code and host.db.exists("Chief Complaint Template", {"template_code": self.template_code, "name": ["!=", self.name or ""]}):
            host.throw(_("Template code {0} already exists.").format(self.template_code))


@host.whitelist()
def get_templates_by_specialty(specialty=None):
    host.has_permission("Chief Complaint Template", "read", throw=True)
    filters = {"is_active": 1}
    if specialty:
        filters["specialty"] = specialty
    return host.get_list("Chief Complaint Template", filters=filters, fields=["name", "template_name", "template_code", "chief_complaint_text as complaint_text", "urgency_level"], order_by="template_name")


@host.whitelist()
def apply_template(template_name):
    host.has_permission("Chief Complaint Template", "read", throw=True)
    doc = host.get_doc("Chief Complaint Template", template_name)
    host.db.set_value("Chief Complaint Template", template_name, {"use_count": (doc.use_count or 0) + 1, "last_used": now_datetime()}, update_modified=False)
    return {"complaint_text": doc.chief_complaint_text, "hpi": doc.hpi_template, "review_of_systems": doc.review_of_systems_template, "examination": doc.examination_template,
        "symptom_duration": doc.default_duration, "urgency_level": doc.urgency_level, "follow_up_questions": doc.follow_up_questions}
