# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""HMO Remittance: a payment advice from an HMO, allocated claim by claim. Submitting it records each payment as an VeloraERP Receipt against the claim's insurer
invoice, with withheld tax and any disallowed balance going to their own accounts, and updates the claim batches.

The money has to reconcile exactly: the cash allocated to claims must equal what reached the bank, and the tax allocated what the HMO withheld. Capitation-only remittances can be reversed from the original advice after verifying the exact linked receipts; claim reversals remain blocked."""


from decimal import Decimal

from carematrix import host
from carematrix import ledger
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import flt

from carematrix.utils import billing
from carematrix.utils import billing_math as bm
from carematrix.utils import hmo_claims as hc


class HMORemittance(Document):
    def validate(self):
        if not self.items:
            host.throw(_("List what this remittance pays."))
        if host.db.exists("HMO Remittance", {"hmo": self.hmo, "payment_reference": self.payment_reference, "docstatus": 1, "name": ["!=", self.name or ""]}):
            host.throw(_("Advice {0} from {1} has already been recorded.").format(self.payment_reference, self.hmo))
        seen = set()
        for r in self.items:
            if flt(r.amount_paid) <= 0:
                host.throw(_("Row {0}: the amount paid must be more than zero.").format(r.idx))
            if flt(r.wht_amount) < 0 or flt(r.disallowed_amount) < 0:
                host.throw(_("Row {0}: amounts cannot be negative.").format(r.idx))
            if flt(r.disallowed_amount) and not r.reason:
                host.throw(_("Row {0}: say why part of this claim was disallowed.").format(r.idx))
            key = r.insurance_claim if r.item_type == "Claim" else r.capitation_run
            if not key:
                host.throw(_("Row {0}: choose the {1}.").format(r.idx, "claim" if r.item_type == "Claim" else "capitation run"))
            if (r.item_type, key) in seen:
                host.throw(_("Row {0}: {1} is listed twice.").format(r.idx, key))
            seen.add((r.item_type, key))
            self.check_row(r)
        self.allocated_cash, self.allocated_wht, self.allocated_disallowed, self.difference, _problems = hc.reconcile(self.amount_received, self.withholding_tax, self.items)  # (a mismatch is reported when the remittance is submitted)

    def check_row(self, r):
        if r.item_type == "Claim":
            c = host.db.get_value("Insurance Claim", r.insurance_claim, ["insurance_company", "claim_status", "insurer_sales_invoice"], as_dict=True)
            if not c or c.insurance_company != self.hmo:
                host.throw(_("Row {0}: that claim is not for {1}.").format(r.idx, self.hmo))
            if c.claim_status not in ("Approved", "Partially Approved"):
                host.throw(_("Row {0}: claim {1} is {2}. Record the HMO's decision on it before recording a payment.").format(r.idx, r.insurance_claim, c.claim_status))
            if flt(r.disallowed_amount) and self.docstatus == 0:
                owed = bm.money(ledger.outstanding(c.insurer_sales_invoice))
                if abs(owed - flt(r.amount_paid) - flt(r.wht_amount) - flt(r.disallowed_amount)) > 0.005:
                    host.throw(_("Row {0}: the disallowed amount should be what is left after the payment and tax ({1}).").format(r.idx, bm.money(owed - flt(r.amount_paid) - flt(r.wht_amount))))
        else:
            if r.item_type != "Capitation": host.throw("Choose Claim or Capitation.")
            if flt(r.disallowed_amount): host.throw("Capitation disallowances require a separately controlled adjustment.")
            run = host.db.get_value("HMO Capitation Run", r.capitation_run, ["hmo", "docstatus"], as_dict=True)
            if not run or run.hmo != self.hmo or run.docstatus != 1:
                host.throw(_("Row {0}: that capitation run is not a submitted run for {1}.").format(r.idx, self.hmo))

    def before_submit(self):
        from carematrix.standalone import party_lock
        party_lock(self.hmo)
        if host.db.exists("HMO Remittance", {"hmo": self.hmo, "payment_reference": self.payment_reference, "docstatus": 1, "name": ["!=", self.name]}):
            host.throw("Duplicate HMO remittance reference.")
        self.allocated_cash, self.allocated_wht, self.allocated_disallowed, self.difference, problems = hc.reconcile(self.amount_received, self.withholding_tax, self.items)
        if problems:
            host.throw("<br>".join(problems), title=_("Does not reconcile"))

    def on_submit(self):
        from carematrix.carematrix.doctype.hmo_claim_batch.hmo_claim_batch import refresh_batches_for_claims

        claims = []
        for r in self.items:
            if r.item_type == "Claim":
                claim = host.get_doc("Insurance Claim", r.insurance_claim)
                out = claim.record_payment(r.amount_paid, self.payment_reference, self.remittance_date, self.mode_of_payment, write_off_remainder=1 if flt(r.disallowed_amount) else 0, withholding_tax=r.wht_amount)
                if flt(r.disallowed_amount) and r.reason and not claim.denial_reason_link:
                    host.db.set_value("Insurance Claim", claim.name, "denial_reason_link", r.reason, update_modified=False)
                host.db.set_value("HMO Remittance Item", r.name, "payment_entry", out["payment_entry"], update_modified=False)
                claims.append(claim.name)
            else:
                run = host.get_doc("HMO Capitation Run", r.capitation_run)
                out = run.record_receipt(r.amount_paid, self.payment_reference, self.remittance_date, self.mode_of_payment, r.wht_amount)
                host.db.set_value("HMO Remittance Item", r.name, "payment_entry", out["payment_entry"], update_modified=False)
        refresh_batches_for_claims(claims)

    def before_cancel(self):
        from carematrix import standalone
        if any(r.item_type != 'Capitation' for r in self.items):
            host.throw('Claim remittance reversal requires a qualified settlement reconciliation. No records were changed.')
        standalone.party_lock(self.hmo)
        if ledger.integrated():
            self._verify_erp_receipts()
            return
        for r in self.items:
            run=host.get_doc('HMO Capitation Run',r.capitation_run)
            event=standalone.get(r.payment_entry)
            if not event or event.docstatus!=1 or event.event_type!='Receipt' or event.source_doctype!=run.doctype or event.source_document!=run.name or event.external_reference!=self.payment_reference or event.invoice_reference!=run.sales_invoice or standalone.money(event.amount)!=standalone.money(standalone.money(r.amount_paid)+standalone.money(r.wht_amount)) or standalone.money(event.cash_amount)!=standalone.money(r.amount_paid):
                host.throw('Remittance receipt does not reconcile to the original allocation.')
            standalone.cancel(event.name)
            run.db_set('amount_outstanding',ledger.outstanding(run.sales_invoice))

    def _verify_erp_receipts(self):
        from velora import get_doc
        from velora.permissions import check_permission
        from carematrix.standalone import money
        from carematrix.erp_links import active_remittance_owners
        check_permission(host.registry.get('Receipt'), 'cancel')
        seen=set()
        for r in self.items:
            run=get_doc('HMO Capitation Run',r.capitation_run)
            if run.docstatus!=1 or run.hmo!=self.hmo or not r.payment_entry or r.payment_entry in seen:
                host.throw('Remittance has missing or conflicting capitation receipt references.')
            seen.add(r.payment_entry)
            receipt=get_doc('Receipt',r.payment_entry)
            invoice=get_doc('Sales Invoice',run.sales_invoice)
            total=money(r.amount_paid)+money(r.wht_amount)
            credit=[l for l in receipt.lines if l.entry_side=='Credit']
            debit=[l for l in receipt.lines if l.entry_side=='Debit']
            if (receipt.docstatus!=1 or receipt.purpose!='Customer Receipt' or receipt.source_doctype!=run.doctype
                or receipt.source_document!=run.name or receipt.instrument_reference!=self.payment_reference
                or receipt.receipt_date!=host.getdate(self.remittance_date) or receipt.payment_method!=self.mode_of_payment
                or invoice.docstatus!=1 or invoice.source_doctype!=run.doctype or invoice.source_document!=run.name
                or receipt.currency!=invoice.currency or Decimal(str(receipt.exchange_rate)) != Decimal(1)
                or money(receipt.total_amount)!=money(r.amount_paid) or money(receipt.total_accounting_amount)!=total
                or len(credit)!=1 or credit[0].party_type!='Customer' or credit[0].party!=invoice.party
                or credit[0].invoice_reference!=invoice.name or money(credit[0].allocation_amount)!=total or money(credit[0].amount)!=total
                or len(debit)!=(1 if money(r.wht_amount) else 0) or any(l.party or l.invoice_reference for l in debit)
                or sum((money(l.amount) for l in debit),money(0))!=money(r.wht_amount)
                or active_remittance_owners(receipt.name)!={self.name}):
                host.throw('ERP remittance receipt does not reconcile to the original capitation allocation.')

    def on_cancel(self):
        if not ledger.integrated(): return
        from velora import get_doc
        # The remittance is already marked cancelled in the same transaction.
        # Native Receipt.cancel enforces the ERP posting and dependency controls.
        for r in self.items:
            receipt=get_doc('Receipt',r.payment_entry)
            receipt.cancel(reason=f'Reversal of HMO Remittance {self.name}')
            run=host.get_doc('HMO Capitation Run',r.capitation_run)
            run.db_set('amount_outstanding',ledger.outstanding(run.sales_invoice))
