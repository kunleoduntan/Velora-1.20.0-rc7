# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Insurance Claim: a request to an insurer to pay its share of an invoice.

Life of a claim: Draft -> Submitted -> Pending (insurer acknowledged) / Under Review -> Approved, Partially Approved or Denied -> Paid; a refused claim can be appealed and resubmitted.
The status moves only through the methods below, each with the checks it needs. Payment is recorded as an VeloraERP Receipt against the insurer's Sales Invoice; if the
insurer pays less than was billed, the difference is written off through a Receipt deduction (an accounting-correct short-payment), never silently dropped."""


from carematrix import host
from carematrix import ledger, settlement
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import cint, flt, getdate, now_datetime, nowdate, strip_html

from carematrix.utils import billing
from carematrix.utils import billing_math as bm
from carematrix.utils.clinical import age_string

DECIDABLE = ("Submitted", "Pending", "Under Review", "Resubmitted")
PAYABLE = ("Approved", "Partially Approved")
INVOICE_CLAIM_TYPE = {"Outpatient": "Outpatient", "Inpatient": "Inpatient", "Emergency": "Emergency", "Surgery": "Inpatient", "Diagnostics": "Outpatient"}


class InsuranceClaim(Document):
    def validate(self):
        self.claim_date = self.claim_date or nowdate()
        self.fetch_context()
        self.total_items()
        self.set_deadline()
        self.claim_status = self.claim_status or "Draft"

    def fetch_context(self):
        self.patient_name = host.db.get_value("Healthcare Patient", self.patient, "patient_name")
        self.insurance_company_name = self.insurance_company
        if self.health_insurance_policy:
            pol = host.db.get_value("Health Insurance Policy", self.health_insurance_policy, ["patient", "policy_number", "coverage_percentage", "policy_holder_name", "group_number"], as_dict=True)
            if pol:
                if pol.patient != self.patient:
                    host.throw(_("That policy belongs to a different patient."))
                self.insurance_policy, self.coverage_percentage = pol.policy_number, pol.coverage_percentage
                self.policy_holder_name = self.policy_holder_name or pol.policy_holder_name
                self.group_number = self.group_number or pol.group_number

    def total_items(self):
        if not self.claim_items:
            host.throw(_("A claim needs at least one line."))
        for row in self.claim_items:
            if flt(row.quantity)<0 or flt(row.unit_price)<0:host.throw("Claim quantity and unit price must not be negative.")
            row.amount = bm.money(flt(row.quantity or 1) * flt(row.unit_price))
        self.total_billed_amount = bm.money(sum(flt(r.amount) for r in self.claim_items))
        self.expected_coverage = self.total_billed_amount
        self.patient_liability_after_approval = flt(self.patient_responsibility)
        if self.claim_status in PAYABLE + ("Denied", "Paid"):
            denied, shortfall, outstanding, _status = bm.settle_claim(self.total_billed_amount, self.total_approved_amount, self.payment_amount)
            self.total_denied_amount, self.rejection_shortfall = denied, denied

    def set_deadline(self):
        days = host.db.get_value("Healthcare Insurance Company", self.insurance_company, "timely_filing_limit")
        dates = [getdate(r.service_date) for r in self.claim_items if r.service_date]
        self.filing_deadline = bm.claim_deadline(min(dates), cint(days)) if dates else None

    # ---- the claim's life ---------------------------------------------------------------------------------
    def _only(self, *states):
        if self.claim_status not in states:
            host.throw(_("This claim is {0}; that is only possible when it is {1}.").format(self.claim_status, " or ".join(states)))

    @host.whitelist()
    def submit_claim(self, method="Electronic", late_filing_reason=None):
        self.check_permission("write")
        self._only("Draft")
        missing = []
        if not (self.primary_diagnosis_code or "").strip():
            missing.append(_("the primary diagnosis code"))
        auth_needed = cint(host.db.get_value("Healthcare Insurance Company", self.insurance_company, "authorization_required"))
        if auth_needed and not (self.authorization_number or "").strip():
            missing.append(_("the authorisation number (this insurer requires one)"))
        if missing:
            host.throw(_("Before submitting, add: {0}.").format(", ".join(missing)))
        late = bool(self.filing_deadline and getdate(self.filing_deadline) < getdate(nowdate()))
        if late and len(strip_html(late_filing_reason or "").strip()) < 10:
            host.throw(_("The insurer's filing deadline ({0}) has passed. Record the exception you obtained (who agreed, and when) to file it late.").format(self.filing_deadline))
        if late:
            self.db_set("late_filing_reason", late_filing_reason)
            self.add_comment("Info", _("Filed after the deadline ({0}). Reason: {1}").format(self.filing_deadline, strip_html(late_filing_reason)))
        self.db_set({"claim_status": "Submitted", "submitted_date": nowdate(), "submitted_by": host.session.user, "submission_method": method, "claim_reference_number": self.name})
        return {"status": "Submitted"}

    @host.whitelist()
    def acknowledge(self, acknowledgment_number=None):
        self.check_permission("write")
        self._only("Submitted", "Resubmitted")
        self.db_set({"claim_status": "Pending", "received_by_insurer": 1, "acknowledgment_number": acknowledgment_number})
        return {"status": "Pending"}

    @host.whitelist()
    def record_decision(self, approved_amount, denial_reason=None, denial_code=None, notes=None, denial_reason_link=None):
        self.check_permission("write")
        self._only(*DECIDABLE)
        approved, billed = bm.money(approved_amount), bm.money(self.total_billed_amount)
        if approved < 0 or approved > billed + 0.005:
            host.throw(_("The approved amount must be between 0 and the {0} billed.").format(billed))
        if approved < billed and not strip_html(denial_reason or "").strip():
            host.throw(_("The insurer approved less than was billed: record the reason it gave."))
        denied, _short, _out, status = bm.settle_claim(billed, approved, 0)
        days = (getdate(nowdate()) - getdate(self.submitted_date)).days if self.submitted_date else None
        self.db_set({"claim_status": status, "total_approved_amount": approved, "total_denied_amount": denied, "rejection_shortfall": denied, "adjudication_date": nowdate(), "turnaround_days": days,
            "claim_denied": 1 if status == "Denied" else 0, "denial_reason": denial_reason if denied else None, "denial_code": denial_code if denied else None, "denial_reason_link": denial_reason_link if denied else None, "denial_date": nowdate() if denied else None,
            "approval_notes": notes, "outstanding_amount": approved})
        host.db.set_value("Healthcare Insurance Company", self.insurance_company, "total_claims_approved", cint(host.db.get_value("Healthcare Insurance Company", self.insurance_company, "total_claims_approved")) + (1 if approved else 0))
        return {"status": status, "denied": denied}

    @host.whitelist()
    def file_appeal(self, reason):
        self.check_permission("write")
        self._only("Denied", "Partially Approved")
        if not strip_html(reason or "").strip():
            host.throw(_("Give the grounds for the appeal."))
        self.db_set({"appeal_filed": 1, "appeal_date": nowdate(), "appeal_status": "Filed", "resubmission_reason": reason})
        return {"appeal": "Filed"}

    @host.whitelist()
    def resubmit(self, reference=None):
        self.check_permission("write")
        self._only("Denied", "Partially Approved")
        if not cint(self.appeal_filed):
            host.throw(_("File the appeal (with its grounds) before resubmitting."))
        self.db_set({"claim_status": "Resubmitted", "resubmission_required": 1, "resubmitted_date": nowdate(), "resubmission_reference": reference, "claim_denied": 0})
        return {"status": "Resubmitted"}

    @host.whitelist()
    @settlement.atomic_settlement
    def record_payment(self, amount, reference, payment_date=None, mode_of_payment=None, write_off_remainder=0, withholding_tax=0):
        """Record money received from the insurer. With write_off_remainder, whatever the insurer will not pay (billed minus paid) is written off through the Receipt."""
        self.check_permission("write")
        self._only(*PAYABLE)
        amount, wht = bm.money(amount), bm.money(withholding_tax)
        if amount <= 0:
            host.throw(_("The amount received must be more than zero."))
        if wht < 0:
            host.throw(_("Withholding tax cannot be negative."))
        if not self.insurer_sales_invoice:
            host.throw(_("There is no Sales Invoice for the insurer to receive this against."))
        if not (reference or "").strip():
            host.throw(_("Enter the insurer's payment reference (remittance or transfer number)."))
        settlement.require_new_reference((self.doctype,self.name), reference)
        if not ledger.is_submitted(ledger.SALES,self.insurer_sales_invoice):
            host.throw("The insurer invoice must be posted before settlement.")
        owed = bm.money(ledger.outstanding(self.insurer_sales_invoice))
        approved_left = bm.money(flt(self.total_approved_amount) - flt(self.payment_amount) - flt(self.wht_amount))
        if amount + wht > approved_left + 0.005:
            host.throw(_("The insurer only approved {0} more; this payment settles {1} (cash {2} + tax withheld {3}).").format(approved_left, bm.money(amount + wht), amount, wht))
        writeoff = bm.money(owed - amount - wht) if cint(write_off_remainder) else 0.0
        if amount + wht > owed + 0.005:
            host.throw("Settlement exceeds invoice outstanding.")
        if writeoff < 0:
            host.throw(_("Nothing to write off: the amount received and tax withheld are more than the {0} outstanding.").format(owed))
        deductions = []
        if wht:
            deductions.append((settlement.deduction_account("wht_receivable_account", "Withholding tax receivable"), wht, _("Withholding tax on claim {0}").format(self.name)))
        if writeoff:
            deductions.append((settlement.deduction_account("claim_writeoff_account", "Claim write-off"), writeoff, _("Claim {0}: not paid by the insurer").format(self.name)))
        entry = self._payment_entry(amount, deductions, reference, payment_date or nowdate(), mode_of_payment)
        remaining = bm.money(ledger.outstanding(self.insurer_sales_invoice))
        self.db_set({"payment_received": 1, "payment_amount": bm.money(flt(self.payment_amount) + amount), "payment_date": payment_date or nowdate(), "payment_reference": reference, "payment_entry": entry,
            "writeoff_amount": bm.money(flt(self.writeoff_amount) + writeoff), "wht_amount": bm.money(flt(self.wht_amount) + wht), "outstanding_amount": remaining, "claim_status": "Paid" if remaining <= 0.005 else self.claim_status})
        billing.sync_invoice_payment(self.patient_invoice) if self.patient_invoice else None
        return {"payment_entry": entry, "outstanding": remaining}

    def _payment_entry(self, amount, deductions, reference, when, mode):
        """One Receipt against the insurer's Sales Invoice: the cash received, plus each deduction (withheld tax, write-off) to its own account."""
        name, ok = ledger.receive(customer=billing.customer_for_insurer(self.insurance_company), amount=amount, method=mode or "Bank Transfer", on=when,
                                  currency=billing.cfg("default_currency"), reference=reference, invoice=self.insurer_sales_invoice, deductions=deductions,
                                  narration=_("Claim {0}").format(self.name), source=("Insurance Claim", self.name))
        settlement.require_posted(name, ok)
        return name


def claim_from_invoice(invoice):
    """Create (or return) the claim for a submitted invoice's insurer share."""
    inv = host.get_doc("Patient Invoice", invoice)
    inv.check_permission("read")
    host.has_permission("Insurance Claim", "create", throw=True)
    if inv.docstatus != 1:
        host.throw(_("Submit the invoice before claiming."))
    if inv.insurance_claim and host.db.exists("Insurance Claim", inv.insurance_claim):
        return inv.insurance_claim
    if flt(inv.insurance_coverage) <= 0 or not inv.insurance_company:
        host.throw(_("This invoice has no insurer share to claim."))
    code = None
    if inv.encounter:
        diag = host.get_all("Consultation Diagnosis", filters={"parent": inv.encounter, "parenttype": "Patient Encounter"}, pluck="diagnosis", limit_page_length=1)
        code = host.db.get_value("Clinical Diagnosis", diag[0], "icd_10_code") if diag else None
    claim = host.get_doc({
        "doctype": "Insurance Claim", "patient": inv.patient, "claim_date": nowdate(), "claim_type": INVOICE_CLAIM_TYPE.get(inv.invoice_type, "Outpatient"), "insurance_company": inv.insurance_company,
        "health_insurance_policy": inv.health_insurance_policy, "insurance_policy": inv.insurance_policy, "authorization_number": inv.authorization_number, "admission": inv.admission, "encounter": inv.encounter,
        "primary_diagnosis_code": code, "patient_invoice": inv.name, "insurer_sales_invoice": inv.insurer_sales_invoice, "patient_responsibility": inv.patient_responsibility, "copay_amount": inv.copay_amount,
        "claim_items": [{"service_name": r.item_name, "description": r.description, "item_code": r.item_code, "kind": r.kind, "service_date": r.service_date, "quantity": r.qty,
            "unit_price": bm.money(flt(r.insurance_amount) / flt(r.qty)) if flt(r.qty) else 0, "patient_invoice_item": r.name,
            "authorization_code": host.db.get_value("HMO Authorization", r.authorization, "approval_code") if r.authorization else inv.authorization_number} for r in inv.invoice_items if flt(r.insurance_amount) > 0],
    })
    claim.flags.ignore_mandatory = True  # the diagnosis code may still need adding; it is required before the claim can be submitted
    claim.insert()
    host.db.set_value("Patient Invoice", inv.name, "insurance_claim", claim.name)
    return claim.name


@host.whitelist()
def get_claim_pipeline():
    """Claims by stage, with how much money is in each (for the finance dashboard)."""
    host.has_permission("Insurance Claim", "read", throw=True)
    rows = host.get_list("Insurance Claim", fields=["claim_status", {"COUNT": "*", "as": "count"}, {"SUM": "total_billed_amount", "as": "total"}, {"SUM": "total_approved_amount", "as": "approved"}, {"SUM": "outstanding_amount", "as": "outstanding"}], group_by="claim_status")
    return rows
