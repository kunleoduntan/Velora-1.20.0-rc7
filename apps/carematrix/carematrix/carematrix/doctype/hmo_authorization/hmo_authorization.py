# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""HMO Authorization: a request to the HMO for approval, and its answer (approval code, validity, what was approved and how much).

Draft -> Requested -> Approved / Partially Approved / Denied -> (Expired or Closed). The status moves only through the checked methods below.
Billing matches each charge to an approval: the HMO is billed only up to what it approved. Emergencies start a notification that is due within the HMO's window.
An admission approval tracks days used against days approved, and an extension adds days to it."""


from carematrix import host, policy
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import add_days, cint, flt, get_datetime, getdate, now_datetime, nowdate, strip_html

from carematrix.utils import billing
from carematrix.utils import billing_math as bm
from carematrix.utils import hmo

ITEMLESS = ("Admission", "Emergency Notification", "Referral", "Extension")


class HMOAuthorization(Document):
    def validate(self):
        self.fill_policy()
        self.estimated_total = bm.money(sum(flt(i.estimated_cost) for i in self.items or []))
        if self.valid_from and self.valid_to and getdate(self.valid_to) < getdate(self.valid_from):
            host.throw(_("The approval cannot end before it starts."))
        if self.request_type == "Extension":
            parent = host.db.get_value("HMO Authorization", self.extension_of, ["patient", "status", "request_type"], as_dict=True) if self.extension_of else None
            if not parent or parent.patient != self.patient:
                host.throw(_("An extension must name an earlier authorisation for the same patient."))
            if parent.status not in hmo.LIVE_STATUSES:
                host.throw(_("Only an approved authorisation can be extended."))
        self.status = self.status or "Draft"

    def fill_policy(self):
        pol = host.db.get_value("Health Insurance Policy", self.health_insurance_policy, ["patient", "insurance_company", "enrollee_id", "hmo_plan"], as_dict=True)
        if not pol:
            host.throw(_("Choose the patient's policy."))
        if pol.patient != self.patient:
            host.throw(_("That policy belongs to a different patient."))
        self.patient_name = host.db.get_value("Healthcare Patient", self.patient, "patient_name")
        self.hmo, self.enrollee_id, self.hmo_plan = pol.insurance_company, pol.enrollee_id, pol.hmo_plan

    def _only(self, *states):
        if self.status not in states:
            host.throw(_("This authorisation is {0}; that is only possible when it is {1}.").format(self.status, " or ".join(states)))

    @host.whitelist()
    def submit_request(self, channel=None):
        """Send the request to the HMO (or, for an emergency, record that the HMO was notified)."""
        self.check_permission("write")
        self._only("Draft")
        if self.request_type not in ITEMLESS and not self.items:
            host.throw(_("List the services you are asking the HMO to approve."))
        if self.request_type not in ("Emergency Notification", "Admission") and not (strip_html(self.clinical_justification or "").strip() and (self.diagnosis or self.diagnosis_code)):
            host.throw(_("The HMO needs the clinical justification and the diagnosis."))
        now = now_datetime()
        values = {"status": "Requested", "requested_by": host.session.user, "requested_on": now, "request_channel": channel or self.request_channel}
        if self.request_type == "Emergency Notification":
            values["notified_on"] = now
            values["notification_overdue"] = 1 if (self.notification_due_by and get_datetime(self.notification_due_by) < now) else 0
        self.db_set(values)
        return {"status": "Requested"}

    @host.whitelist()
    def record_response(self, decision, approval_code=None, valid_from=None, valid_to=None, approved_total=None, approved_days=None, hmo_contact=None, conditions=None, denial_reason_code=None, denial_reason=None, item_decisions=None):
        """Record the HMO's answer. item_decisions: [{"name": row name, "item_status": "Approved"/"Denied", "approved_quantity", "approved_amount"}]."""
        self.check_permission("write")
        self._only("Requested")
        if decision not in ("Approved", "Partially Approved", "Denied"):
            host.throw(_("The decision is Approved, Partially Approved or Denied."))
        responded = now_datetime()
        values = {"responded_on": responded, "hmo_contact": hmo_contact, "conditions": conditions, "turnaround_hours": hmo.turnaround_hours(self.requested_on or responded, responded)}
        values["sla_breached"] = 1 if values["turnaround_hours"] > flt(billing.cfg("hmo_authorization_sla_hours", 24)) else 0
        if decision == "Denied":
            if not (strip_html(denial_reason or "").strip() or denial_reason_code):
                host.throw(_("Record why the HMO denied the request."))
            for it in self.items or []:
                host.db.set_value("HMO Authorization Item", it.name, {"item_status": "Denied", "approved_quantity": 0, "approved_amount": 0}, update_modified=False)
            self.db_set({**values, "status": "Denied", "denial_reason": denial_reason, "denial_reason_code": denial_reason_code, "approved_total": 0})
            return {"status": "Denied"}
        if not (approval_code or "").strip():
            host.throw(_("Record the approval code the HMO gave."))
        code = approval_code.strip()
        if host.db.exists("HMO Authorization", {"hmo": self.hmo, "approval_code": code, "name": ["!=", self.name]}):
            host.throw(_("That approval code has already been used for another authorisation with {0}.").format(self.hmo))
        start = getdate(valid_from or nowdate())
        days = cint(host.db.get_value("Healthcare Insurance Company", self.hmo, "authorization_validity_days")) or 30
        end = getdate(valid_to) if valid_to else getdate(add_days(start, days))
        if end < start:
            host.throw(_("The approval cannot end before it starts."))
        decisions = {d["name"]: d for d in (host.parse_json(item_decisions) if isinstance(item_decisions, str) else item_decisions or [])}
        approved = denied = 0
        total = 0.0
        for it in self.items or []:
            d = decisions.get(it.name, {})
            status = d.get("item_status") or ("Approved" if decision == "Approved" else it.item_status if it.item_status != "Pending" else "Denied")
            qty = flt(d.get("approved_quantity")) if d.get("approved_quantity") not in (None, "") else (flt(it.quantity) if status == "Approved" else 0)
            amount = flt(d.get("approved_amount")) if d.get("approved_amount") not in (None, "") else (flt(it.estimated_cost) if status == "Approved" else 0)
            host.db.set_value("HMO Authorization Item", it.name, {"item_status": status, "approved_quantity": qty, "approved_amount": amount}, update_modified=False)
            approved, denied, total = approved + (status == "Approved"), denied + (status == "Denied"), total + (amount if status == "Approved" else 0)
        if decision == "Partially Approved" and self.items and not (approved and denied):
            host.throw(_("A partial approval needs at least one service approved and one not."))
        if decision == "Approved" and denied:
            host.throw(_("An approval with a denied service is a partial approval."))
        final_total = bm.money(total) if self.items else bm.money(approved_total)
        self.db_set({**values, "status": decision, "approval_code": code, "valid_from": start, "valid_to": end, "approved_total": final_total, "approved_days": cint(approved_days), "remaining_amount": final_total or None})
        if self.request_type == "Extension":
            self.merge_extension(end, cint(approved_days), final_total)
        if self.admission or self.request_type == "Admission":
            self.sync_admission()
        return {"status": decision, "approval_code": code, "valid_to": str(end)}

    def merge_extension(self, end, days, total):
        """An approved extension lengthens the approval it extends (the days, the amount and the end date)."""
        parent = host.get_doc("HMO Authorization", self.extension_of)
        parent.db_set({"valid_to": max(getdate(parent.valid_to), end) if parent.valid_to else end, "approved_days": cint(parent.approved_days) + days, "approved_total": bm.money(flt(parent.approved_total) + total) if flt(parent.approved_total) else parent.approved_total,
            "status": "Approved" if parent.status == "Expired" else parent.status})
        parent.add_comment("Info", _("Extended by {0}: {1} more days.").format(self.name, days))

    def sync_admission(self):
        if self.admission and host.db.exists("Patient Admission", self.admission):
            host.db.set_value("Patient Admission", self.admission, {"authorization_obtained": 1, "authorization_number": self.approval_code, "hmo_authorization": self.name}, update_modified=False)

    @host.whitelist()
    def cancel_request(self, reason):
        self.check_permission("write")
        self._only("Draft", "Requested")
        if not strip_html(reason or "").strip():
            host.throw(_("Give the reason for cancelling."))
        self.db_set({"status": "Cancelled", "conditions": (self.conditions or "") + f"<p>Cancelled: {host.escape_html(reason)}</p>"})

    @host.whitelist()
    def close(self):
        """Finish with an approval (for example after the patient is discharged): billing stops matching against it."""
        self.check_permission("write")
        self._only(*hmo.LIVE_STATUSES, "Expired")
        self.db_set("status", "Closed")

    def refresh_usage(self):
        return hmo.refresh_authorization_usage(self.name)


@host.whitelist()
def request_extension(authorization, days, justification):
    """Ask the HMO for more days on an approved admission."""
    host.has_permission("HMO Authorization", "create", throw=True)
    parent = host.get_doc("HMO Authorization", authorization)
    parent.check_permission("read")
    if parent.status not in hmo.LIVE_STATUSES:
        host.throw(_("Only an approved authorisation can be extended."))
    if cint(days) <= 0 or not strip_html(justification or "").strip():
        host.throw(_("Say how many more days, and why."))
    doc = host.get_doc({"doctype": "HMO Authorization", "patient": parent.patient, "health_insurance_policy": parent.health_insurance_policy, "request_type": "Extension", "extension_of": parent.name, "admission": parent.admission,
        "urgency": "Urgent", "diagnosis": parent.diagnosis, "diagnosis_code": parent.diagnosis_code, "clinical_justification": f"{cint(days)} more days: {justification}"})
    doc.insert()
    return doc.name


@host.whitelist()
def get_authorization_status(patient):
    """The patient's live approvals with what is left on each (for the front desk and the wards)."""
    host.has_permission("HMO Authorization", "read", throw=True)
    return [{k: a.get(k) for k in ("name", "request_type", "status", "approval_code", "valid_to", "approved_total", "used_amount", "approved_days")} for a in hmo.prefetch_authorizations(patient)]
