# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""HMO Capitation Run: the monthly capitation an HMO owes for the enrolled lives that have chosen us as their primary care provider.

Submitting it raises one Sales Invoice to the HMO. While a policy is capitated, its primary-care services (the kinds listed on the HMO) are not billed item by item: the patient pays
only their co-payment, and the rest is recorded as the cost of capitated care, so this run can show what the capitation earned against what the care cost."""


from carematrix import host
from carematrix import ledger, settlement
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import add_days, cint, flt, get_first_day, get_last_day, getdate, nowdate

from carematrix.utils import billing
from carematrix.utils import billing_math as bm


class HMOCapitationRun(Document):
    def validate(self):
        hmo = host.db.get_value("Healthcare Insurance Company", self.hmo, ["pays_capitation", "capitation_rate"], as_dict=True)
        if not hmo or not cint(hmo.pays_capitation):
            host.throw(_("{0} is not set up to pay capitation.").format(self.hmo))
        self.month = get_first_day(self.month)
        self.rate_per_life = flt(self.rate_per_life) or flt(hmo.capitation_rate)
        if self.rate_per_life <= 0:
            host.throw(_("Set the capitation rate per life."))
        if host.db.exists("HMO Capitation Run", {"hmo": self.hmo, "month": self.month, "docstatus": 1, "name": ["!=", self.name or ""]}):
            host.throw(_("{0} already has a submitted capitation run for {1}.").format(self.hmo, self.month))
        seen = set()
        for r in self.lives or []:
            if r.health_insurance_policy in seen:
                host.throw(_("Row {0}: that policy is listed twice.").format(r.idx))
            seen.add(r.health_insurance_policy)
            if not cint(r.included) and not (r.exclusion_reason or "").strip():
                host.throw(_("Row {0}: say why this life is left out.").format(r.idx))
            if cint(r.included):
                pol = host.db.get_value("Health Insurance Policy", r.health_insurance_policy, ["patient", "insurance_company", "docstatus", "policy_status", "start_date", "expiry_date", "is_our_facility_pcp", "enrollee_id"], as_dict=True)
                if (not pol or pol.insurance_company != self.hmo or pol.docstatus != 1 or not cint(pol.is_our_facility_pcp)
                        or pol.policy_status not in ("Active", "Expired") or not pol.start_date or not pol.expiry_date
                        or getdate(pol.start_date) > get_last_day(self.month) or getdate(pol.expiry_date) < self.month):
                    host.throw(_("Row {0}: policy is not eligible for this HMO and capitation month.").format(r.idx))
                if r.patient and r.patient != pol.patient: host.throw("Patient differs from the enrolled policy.")
                r.patient, r.enrollee_id = pol.patient, pol.enrollee_id
            r.amount = bm.money(self.rate_per_life) if cint(r.included) else 0.0
        self.lives_count = len([r for r in self.lives or [] if cint(r.included)])
        self.total_amount = bm.money(sum(flt(r.amount) for r in self.lives or []))
        self.utilisation_amount = self.cost_of_care()
        self.margin = bm.money(self.total_amount - flt(self.utilisation_amount))

    def cost_of_care(self):
        """What the capitated services given to these lives this month would have cost at price list rates (summed from the issued bills)."""
        policies = [r.health_insurance_policy for r in self.lives or [] if cint(r.included)]
        if not policies or not self.month:
            return 0.0
        invoices = host.get_all("Patient Invoice", filters={"health_insurance_policy": ["in", policies], "docstatus": 1, "invoice_date": ["between", [self.month, get_last_day(self.month)]]}, pluck="name")
        return bm.money(sum(flt(a) for a in host.get_all("Patient Invoice Item", filters={"parent": ["in", invoices or [""]], "parenttype": "Patient Invoice"}, pluck="capitation_amount")))

    @host.whitelist()
    def fetch_lives(self):
        """List every active policy for this HMO where we are the primary care provider, for the month."""
        self.check_permission("write")
        month = get_first_day(self.month)
        have = {r.health_insurance_policy for r in self.lives or []}
        added = 0
        for p in host.get_all("Health Insurance Policy", filters={"insurance_company": self.hmo, "is_our_facility_pcp": 1, "docstatus": 1, "policy_status": "Active", "start_date": ["<=", get_last_day(month)], "expiry_date": [">=", month]},
                fields=["name", "patient", "enrollee_id", "enrollee_type"]):
            if p.name not in have:
                self.append("lives", {"health_insurance_policy": p.name, "patient": p.patient, "enrollee_id": p.enrollee_id, "enrollee_type": p.enrollee_type, "included": 1})
                added += 1
        self.save()
        return {"added": added}

    def before_submit(self):
        from carematrix.standalone import party_lock
        party_lock(self.hmo)
        self.validate()
        lives = [r.patient for r in self.lives or [] if cint(r.included)]
        if len(lives) != len(set(lives)): host.throw("The same patient cannot be counted twice in this capitation run.")

    def on_submit(self):
        if not flt(self.total_amount):
            host.throw(_("There is no capitation to invoice: include at least one life."))
        customer = billing.customer_for_insurer(self.hmo)
        account = billing.cfg("capitation_income_account") or billing.cfg("income_account")
        if ledger.integrated() and not account:
            host.throw(_("Set the Capitation Income Account in CareMatrix Settings before submitting."))
        name = f"Capitation {self.hmo} {self.month.strftime('%b %Y') if hasattr(self.month, 'strftime') else self.month}"
        si, submitted = ledger.raise_invoice(customer=customer, invoice_date=nowdate(), due_date=add_days(nowdate(), 30), currency=billing.cfg("default_currency"),
            rows=[{"description": name, "qty": self.lives_count, "rate": bm.money(self.rate_per_life), "kind": "Other"}], reference=self.name, source=(self.doctype,self.name),
            narration=_("HMO Capitation Run {0}").format(self.name), cost_centre=billing.cfg("cost_center"), default_account=account)
        self.db_set({"sales_invoice": si, "amount_outstanding": ledger.outstanding(si)})
        if not submitted:
            billing.notify_billing(self.name, _("Sales Invoice {0} is waiting for approval in the accounts.").format(si))

    def on_cancel(self):
        ledger.cancel("Sales Invoice", self.sales_invoice)

    @host.whitelist()
    @settlement.atomic_settlement
    def record_receipt(self, amount, reference, payment_date=None, mode_of_payment=None, withholding_tax=0):
        """Money received for this run, with any tax the HMO withheld going to the withholding-tax receivable account."""
        self.check_permission("write")
        amount, wht = bm.money(amount), bm.money(withholding_tax)
        if amount <= 0 or not self.sales_invoice or self.docstatus != 1:
            host.throw(_("Record an amount against a submitted capitation run."))
        settlement.require_new_reference((self.doctype,self.name), reference)
        if wht < 0: host.throw("Withholding tax cannot be negative.")
        if not ledger.is_submitted(ledger.SALES,self.sales_invoice): host.throw("Capitation invoice must be posted before settlement.")
        owed = bm.money(ledger.outstanding(self.sales_invoice))
        if amount + wht > owed + 0.005:
            host.throw(_("The run has only {0} outstanding.").format(owed))
        deductions = [(settlement.deduction_account("wht_receivable_account", "Withholding tax receivable"), wht, _("Withholding tax on capitation {0}").format(self.name))] if wht else []
        name, ok = ledger.receive(customer=billing.customer_for_insurer(self.hmo), amount=amount, method=mode_of_payment or "Bank Transfer", on=payment_date or nowdate(),
                                  currency=billing.cfg("default_currency"), reference=reference, invoice=self.sales_invoice, deductions=deductions,
                                  narration=_("Capitation {0}").format(self.name), source=("HMO Capitation Run", self.name))
        settlement.require_posted(name, ok)
        remaining = bm.money(ledger.outstanding(self.sales_invoice))
        self.db_set("amount_outstanding", remaining)
        return {"payment_entry": name, "outstanding": remaining, "posted": ok}
