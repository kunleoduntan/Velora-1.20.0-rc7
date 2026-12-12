# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Treatment Protocol: an approved, versioned clinical pathway. Only an Approved, active protocol is offered to clinicians."""


from carematrix import host, policy
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import cint, getdate, nowdate



class TreatmentProtocol(Document):
    def validate(self):
        steps = self.protocol_steps or []
        numbers = [cint(s.step_number) for s in steps if s.step_number]
        if len(numbers) != len(set(numbers)):
            host.throw(_("Step numbers must be unique."))
        self.step_count = len(steps)
        self.total_duration_days = sum(cint(s.duration_days) for s in steps)
        self.medication_count = sum(1 for s in steps if s.step_type == "Medication")
        self.investigation_count = sum(1 for s in steps if s.step_type == "Investigation")
        if self.next_review_date and self.last_updated and getdate(self.next_review_date) < getdate(self.last_updated):
            host.throw(_("The next review date cannot be before the last update."))
        if self.approval_status == "Approved" and not self.flags.in_approval and not self.is_new() and self._clinical_content_changed():
            self.approval_status = "Draft"  # a changed protocol must be approved again
            host.msgprint(_("The protocol changed, so it needs to be approved again before clinicians see it."), alert=True, indicator="orange")

    def _clinical_content_changed(self):
        before = self.get_doc_before_save()
        if not before:
            return False
        keys = ("indications", "contraindications", "standard_medications", "required_investigations", "monitoring_parameters", "escalation_criteria", "exclusion_criteria")
        if any((before.get(k) or "") != (self.get(k) or "") for k in keys):
            return True
        old = [(s.step_number, s.step_title, s.description, s.duration_days, s.step_type) for s in before.protocol_steps or []]
        return old != [(s.step_number, s.step_title, s.description, s.duration_days, s.step_type) for s in self.protocol_steps or []]

    @host.whitelist()
    def approve(self):
        if not policy.can("protocol.approve"):
            host.throw(_("Only a medical director or consultant can approve a protocol."), host.PermissionError)
        if not self.protocol_steps:
            host.throw(_("A protocol needs at least one step before it can be approved."))
        self.flags.in_approval = True
        self.db_set({"approval_status": "Approved", "approved_by": host.session.user, "approval_date": nowdate(), "last_updated": nowdate()})
        return {"status": "Approved"}

    @host.whitelist()
    def retire(self):
        if not policy.can("protocol.approve"):
            host.throw(_("Only a medical director or consultant can retire a protocol."), host.PermissionError)
        self.db_set({"approval_status": "Retired", "is_active": 0})
        return {"status": "Retired"}


@host.whitelist()
def get_protocols_by_diagnosis(diagnosis):
    host.has_permission("Treatment Protocol", "read", throw=True)
    return host.get_list("Treatment Protocol", filters={"condition_disease": diagnosis, "is_active": 1, "approval_status": "Approved"},
        fields=["name", "protocol_name", "protocol_code", "evidence_level", "total_duration_days", "version"], order_by="protocol_name")


@host.whitelist()
def get_protocol_steps(protocol_name):
    host.has_permission("Treatment Protocol", "read", throw=True)
    if host.db.get_value("Treatment Protocol", protocol_name, "approval_status") != "Approved":
        host.throw(_("This protocol has not been approved."))
    return host.get_all("Treatment Protocol Step", filters={"parent": protocol_name, "parenttype": "Treatment Protocol"}, fields=["step_number", "step_title", "description", "duration_days", "responsible_role", "is_mandatory", "step_type"], order_by="step_number")
