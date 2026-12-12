# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Payment: a receipt for money taken from a patient. Submitting it posts an VeloraERP Receipt (against the invoice's Sales Invoice, or as an advance/deposit).

Card numbers are never stored: only the last four digits, and only if entered."""


from carematrix import host
from carematrix import ledger
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import cint, flt, nowdate

from carematrix.utils import billing
from carematrix.utils import billing_math as bm
from carematrix.utils.clinical import fill_patient_info


class PatientPayment(Document):
    def validate(self):
        fill_patient_info(self)
        if self.admission and host.db.get_value("Patient Admission", self.admission, "patient") != self.patient:
            host.throw(_("That admission belongs to a different patient."))
        if self.appointment and host.db.get_value("Patient Appointment", self.appointment, "patient") != self.patient:
            host.throw(_("That appointment belongs to a different patient."))
        self.payment_date = self.payment_date or nowdate()
        if flt(self.payment_amount) <= 0:
            host.throw(_("The amount must be more than zero."))
        if self.card_last4 and not (str(self.card_last4).isdigit() and len(str(self.card_last4)) == 4):
            host.throw(_("Enter only the LAST FOUR digits of the card, never the whole number."))
        if self.mode_of_payment and self.mode_of_payment != "Cash" and not (self.transaction_id or self.transfer_reference or self.cheque_number or self.mobile_payment_reference):
            host.throw(_("Enter the transaction or reference number for a {0} payment.").format(self.mode_of_payment))
        self.validate_invoice()
        self.payment_status = "Cancelled" if self.docstatus == 2 else "Completed" if self.docstatus == 1 else "Pending"

    def validate_invoice(self):
        self.purpose = self.purpose or ("Invoice Payment" if self.invoice else "Advance Payment")
        if self.purpose != "Invoice Payment":
            return self.validate_deposit()
        if not self.invoice:
            host.throw(_("Choose the invoice, or choose what the deposit is for."))
        inv = host.db.get_value("Patient Invoice", self.invoice, ["patient", "docstatus", "sales_invoice", "outstanding_amount", "patient_responsibility"], as_dict=True)
        if not inv or inv.patient != self.patient:
            host.throw(_("That invoice belongs to a different patient."))
        if inv.docstatus != 1 or not inv.sales_invoice:
            host.throw(_("The invoice must be submitted before it can be paid."))
        if not ledger.is_submitted("Sales Invoice", inv.sales_invoice):
            host.throw(_("The invoice is still waiting for approval in the accounts, so it cannot be paid yet."))
        self.invoice_amount, self.outstanding_amount = inv.patient_responsibility, inv.outstanding_amount
        if self.docstatus == 0 and bm.money(self.payment_amount) > bm.money(inv.outstanding_amount) + 0.005:
            host.throw(_("The payment ({0}) is more than the {1} outstanding. Record the extra as a deposit.").format(bm.money(self.payment_amount), bm.money(inv.outstanding_amount)))
        self.payment_type = "Full Payment" if bm.money(self.payment_amount) >= bm.money(inv.outstanding_amount) else "Partial Payment"

    def validate_deposit(self):
        """A deposit is money held for the patient, linked to what it is for; it is never tied to an invoice."""
        if self.invoice:
            host.throw(_("A deposit is not paid against an invoice. It is applied to the bill automatically when the bill is issued."))
        self.payment_category, self.payment_type = "Deposit", "Advance Payment"
        if self.purpose == "Admission Deposit":
            adm = host.db.get_value("Patient Admission", self.admission, ["patient", "docstatus", "admission_status"], as_dict=True) if self.admission else None
            if not adm:
                host.throw(_("Choose the admission this deposit is for."))
            if adm.patient != self.patient:
                host.throw(_("That admission belongs to a different patient."))
            if adm.admission_status in ("Discharged", "Cancelled", "Died"):
                host.throw(_("That admission has ended."))
        elif self.purpose == "Appointment Deposit":
            appt = host.db.get_value("Patient Appointment", self.appointment, "patient") if self.appointment else None
            if not appt:
                host.throw(_("Choose the appointment this deposit is for."))
            if appt != self.patient:
                host.throw(_("That appointment belongs to a different patient."))
        elif self.purpose == "Deposit Refund":
            if not (self.refund_reason or "").strip():
                host.throw(_("Give the reason for the refund."))
            self.payment_type = "Refund"
            if self.docstatus == 0 and bm.money(self.payment_amount) > billing.deposit_balance(self.patient) + 0.005:
                host.throw(_("Only {0} is held for this patient, so that much at most can be refunded.").format(billing.deposit_balance(self.patient)))
            if self.admission and bm.money(self.payment_amount) > billing.deposits_received(admission=self.admission) + 0.005 and self.docstatus == 0:
                host.throw(_("That is more than the deposit taken for this admission."))

    def before_submit(self):
        from carematrix.standalone import party_lock
        party_lock(self.patient)
        if self.purpose == 'Deposit Refund' and bm.money(self.payment_amount) > billing.deposit_balance(self.patient):
            host.throw('Refund exceeds the currently available patient deposit.')
        if self.refund_deposit and self.purpose != 'Deposit Refund':
            host.throw('Original patient deposit is only valid for a refund.')
        if self.refund_deposit and not ledger.integrated():
            host.throw('Receipt-specific refund selection is currently available only in ERP-integrated mode.')
        if self.purpose == 'Deposit Refund' and ledger.integrated():
            from carematrix.erp_deposits import select_refund_deposit
            self.refund_deposit = select_refund_deposit(self)

    def on_submit(self):
        self.db_set("receipt_number", self.name)
        customer = billing._customer_for_patient(self.patient)
        method = self.mode_of_payment or "Other"
        ref = self.transaction_id or self.transfer_reference or self.cheque_number or self.mobile_payment_reference or self.name
        currency = billing.cfg("default_currency")
        if self.purpose == "Deposit Refund":
            name, ok = ledger.refund(customer=customer, amount=self.payment_amount, method=method, on=self.payment_date, currency=currency, reference=ref, narration=self.refund_reason, source=(self.doctype,self.name))
            self.db_set({"refund_reference": name, "payment_status": "Completed" if ok else "Pending"})
        else:
            invoice = host.db.get_value("Patient Invoice", self.invoice, "sales_invoice") if self.invoice else None
            name, ok = ledger.receive(customer=customer, amount=self.payment_amount, method=method, on=self.payment_date, currency=currency, reference=ref, invoice=invoice,
                                      advance=not self.invoice, narration=_("Payment {0}").format(self.name), source=("Patient Payment", self.name))
            self.db_set({"payment_entry": name, "payment_status": "Completed" if ok else "Pending"})
            if self.invoice:
                billing.sync_invoice_payment(self.invoice)
        if not ok:
            billing.notify_billing(self.invoice or self.name, _("Payment {0} is waiting for approval in the accounts.").format(self.name))
        self.refresh_deposit_status()

    def refresh_deposit_status(self):
        """Keep the admission's or appointment's deposit status in step with the money actually held."""
        if self.admission:
            adm = host.get_doc("Patient Admission", self.admission)
            required = billing.admission_deposit_required(adm)
            paid = billing.deposits_received(admission=self.admission)
            host.db.set_value("Patient Admission", self.admission, {"deposit_required": required, "deposit_paid": paid, "deposit_status": bm.deposit_status(required, paid, cint(adm.deposit_waived))})
        if self.appointment:
            required = billing.appointment_deposit_required(self.patient)
            paid = billing.deposits_received(appointment=self.appointment)
            host.db.set_value("Patient Appointment", self.appointment, {"deposit_required": required, "deposit_paid": paid, "deposit_status": bm.deposit_status(required, paid)})

    def on_cancel(self):
        if self.purpose == "Deposit Refund":
            ledger.cancel("Payment", self.refund_reference)
        else:
            ledger.cancel("Receipt", self.payment_entry)
        self.db_set("payment_status", "Cancelled")
        if self.invoice:
            billing.sync_invoice_payment(self.invoice)
        self.refresh_deposit_status()


def on_receipt_change(doc, method=None):
    """A Receipt (made here or directly in VeloraERP) settling one of our Sales Invoices brings the Patient Invoice and any claim up to date."""
    for ref in {l.invoice_reference for l in (doc.get("lines") or []) if l.get("invoice_reference")}:
        for field in ("sales_invoice", "insurer_sales_invoice"):
            for name in host.get_all("Patient Invoice", filters={field: ref}, pluck="name"):
                billing.sync_invoice_payment(name)
        for run in host.get_all("HMO Capitation Run", filters={"sales_invoice": ref}, pluck="name"):
            host.db.set_value("HMO Capitation Run", run, "amount_outstanding", ledger.outstanding(ref))
        for claim in host.get_all("Insurance Claim", filters={"insurer_sales_invoice": ref}, pluck="name"):
            host.db.set_value("Insurance Claim", claim, "outstanding_amount", ledger.outstanding(ref))


@host.whitelist()
def take_deposit(patient, amount, mode_of_payment, purpose="Admission Deposit", admission=None, appointment=None, reference=None):
    """Receive a deposit for an admission or an appointment (or an unspecified advance)."""
    host.has_permission("Patient Payment", "create", throw=True)
    host.has_permission("Healthcare Patient", "read", doc=patient, throw=True)
    if admission:
        host.has_permission("Patient Admission", "read", doc=admission, throw=True)
    if appointment:
        host.has_permission("Patient Appointment", "read", doc=appointment, throw=True)
    pay = host.get_doc({"doctype": "Patient Payment", "patient": patient, "payment_date": nowdate(), "payment_amount": flt(amount), "mode_of_payment": mode_of_payment, "purpose": purpose,
        "admission": admission, "appointment": appointment, "transaction_id": reference})
    pay.insert()
    pay.submit()
    return pay.name


@host.whitelist()
def refund_deposit(patient, amount, mode_of_payment, reason, admission=None, reference=None, refund_deposit=None):
    """Return unused deposit to the patient (for example at discharge). Needs a reason and is limited to what is actually held."""
    host.has_permission("Patient Payment", "create", throw=True)
    host.has_permission("Healthcare Patient", "read", doc=patient, throw=True)
    if admission:
        host.has_permission("Patient Admission", "read", doc=admission, throw=True)
    if refund_deposit:
        host.has_permission("Patient Payment", "read", doc=refund_deposit, throw=True)
    pay = host.get_doc({"doctype": "Patient Payment", "patient": patient, "payment_date": nowdate(), "payment_amount": flt(amount), "mode_of_payment": mode_of_payment, "purpose": "Deposit Refund",
        "admission": admission, "refund_reason": reason, "transaction_id": reference, "refund_deposit": refund_deposit})
    pay.insert()
    pay.submit()
    return pay.name


@host.whitelist()
def get_deposit_summary(patient, admission=None):
    """What is held for the patient, and (for an admission) what was asked for, taken and is still needed."""
    host.has_permission("Patient Payment", "read", throw=True)
    host.has_permission("Healthcare Patient", "read", doc=patient, throw=True)
    if admission:
        host.has_permission("Patient Admission", "read", doc=admission, throw=True)
        if host.db.get_value("Patient Admission", admission, "patient") != patient:
            host.throw("Admission does not belong to this patient.")
    out = {"held": billing.deposit_balance(patient)}
    if admission:
        row = host.db.get_value("Patient Admission", admission, ["deposit_required", "deposit_paid", "deposit_status"], as_dict=True)
        out.update({"required": flt(row.deposit_required), "paid": flt(row.deposit_paid), "status": row.deposit_status, "still_needed": bm.money(max(flt(row.deposit_required) - flt(row.deposit_paid), 0))})
    return out
