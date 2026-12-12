# Copyright (c) 2026, Kunle Oduntan and contributors
# For license information, please see license.txt

"""Patient Invoice: the hospital bill for one episode of care (a visit, an admission, an emergency attendance).

  * Lines arrive from the clinical records as charges are made (see carematrix.utils.billing.add_charge); the cashier can add or adjust lines while it is a draft.
  * The insurer's and patient's shares come from the patient's Health Insurance Policy: coverage and co-pay percentages, exclusions, waiting periods, the need for an
    authorisation number and the remaining annual benefit. The shares always add up to the bill exactly.
  * Submitting it creates VeloraERP Sales Invoices (one to the patient, one to the insurer). Payments are VeloraERP Receipts; paid and outstanding are read back from them.
  * A discount above the limit in CareMatrix Settings needs a reason and a second person's approval.
"""


from carematrix import host, policy
from carematrix import ledger
from carematrix.host import _
from carematrix.base import CareDocument as Document
from carematrix.host import add_days, cint, flt, getdate, nowdate, strip_html

from carematrix.utils import billing, hmo
from carematrix.utils import billing_math as bm
from carematrix.utils.clinical import fill_patient_info



class PatientInvoice(Document):
    def validate(self):
        info = fill_patient_info(self)
        contact = host.db.get_value("Healthcare Patient", self.patient, ["mobile", "email"], as_dict=True)
        if contact:
            self.patient_mobile, self.email = contact.mobile, contact.email
        self.invoice_date = self.invoice_date or nowdate()
        self.due_date = self.due_date or self.invoice_date
        if getdate(self.due_date) < getdate(self.invoice_date):
            host.throw(_("The due date cannot be before the invoice date."))
        self.currency = self.currency or billing.cfg("default_currency")
        if self.docstatus == 0:
            self.price_lines()
            self.apply_cover()
            self.check_discount()
        self.invoice_status = self.invoice_status or "Draft"

    # ---- lines -----------------------------------------------------------------------------------------------
    def price_lines(self):
        if not self.invoice_items:
            host.throw(_("Add at least one line."))
        apply_tax = cint(billing.cfg("tax_applicable", 0))
        default_rate = flt(billing.cfg("default_tax_rate", 0))
        for row in self.invoice_items:
            if flt(row.qty) <= 0:
                host.throw(_("Row {0}: the quantity must be more than zero.").format(row.idx))
            if flt(row.rate) < 0:
                host.throw(_("Row {0}: the rate cannot be negative.").format(row.idx))
            row.item_name = row.item_name or row.description
            row.kind = row.kind or "Other"
            live = cint(row.is_billable if row.is_billable is not None else 1) and not cint(row.is_cancelled)
            gross, discount, net = bm.line_net(row.qty, row.rate, row.discount_percentage, row.discount_amount) if live else (0.0, 0.0, 0.0)
            row.amount = net  # the user's discount inputs are left exactly as typed; the effective discount is gross minus net
            rate = (flt(row.tax_rate) or default_rate) if (apply_tax and cint(row.taxable)) else 0.0
            row.tax_rate, row.tax_amount = rate, bm.money(net * rate / 100)
            row.total_amount = bm.money(net + row.tax_amount)

    def apply_cover(self):
        on = getdate(self.invoice_date)
        policy = billing.active_policy(self.patient, on, billing.benefit_category(self.invoice_type, self.benefit_category))
        unverified = False
        if policy is None and self.insurance_company:
            policy, unverified = billing.insurer_default_policy(self.insurance_company), True
        if policy is None:
            self.health_insurance_policy = self.insurance_policy = None
            self.insurance_company = self.insurance_company if unverified else None
            self.insurance_coverage_percentage = 0
        else:
            self.update({"health_insurance_policy": policy["name"], "insurance_company": policy["insurance_company"], "insurance_policy": policy["policy_number"], "insurance_coverage_percentage": policy["coverage_percentage"]})
            if unverified:
                host.msgprint(_("No policy is on file for this patient, so the insurer's standard cover is applied. Record their policy to apply the real limits."), alert=True, indicator="orange")
        emergency = self.invoice_type == "Emergency"
        if policy and emergency:
            policy = {**policy, "waiting_ends": None}  # waiting periods never apply to emergencies
        self.apply_capitation(policy)
        lines, auth_remaining = self.hmo_line_rules(policy, on)
        if policy:
            policy = {**policy, "auth_remaining": auth_remaining}
        shares = bm.split_lines(lines, policy, service_date=on, emergency=emergency, has_authorization=bool((self.authorization_number or "").strip()))
        reasons = []
        for row, share in zip(self.invoice_items, shares):
            ins_net = share["insurer"]
            ins_tax = bm.money(row.tax_amount * ins_net / row.amount) if row.amount else 0.0
            row.insurance_net_amount, row.copay_amount = ins_net, share["copay"]
            row.insurance_amount = bm.money(ins_net + ins_tax)  # the insurer's whole share of the line, tax included
            row.patient_share = bm.money(row.total_amount - row.insurance_amount)
            row.insurance_claim_coverage = 1 if row.insurance_amount > 0 else 0
            if row.insurance_amount <= 0:
                row.authorization = row.authorization_item = None  # an approval is only "used" by a line the HMO actually pays
            row.coverage_note = share["reason"] if (share["reason"] and share["reason"] != "No insurance") else None
            if row.coverage_note and row.coverage_note not in reasons:
                reasons.append(row.coverage_note)
        self.coverage_notes = "; ".join(reasons) or None
        live = [r for r in self.invoice_items if cint(r.is_billable if r.is_billable is not None else 1) and not cint(r.is_cancelled)]
        self.subtotal = bm.money(sum(bm.line_net(r.qty, r.rate)[0] for r in live))
        self.discount_amount = bm.money(self.subtotal - sum(flt(r.amount) for r in live) - sum(flt(r.capitation_amount) for r in live))  # capitation is a contractual adjustment, not a discount
        self.tax_amount = bm.money(sum(flt(r.tax_amount) for r in self.invoice_items))
        self.total_amount = bm.money(sum(flt(r.total_amount) for r in self.invoice_items))
        self.insurance_coverage = bm.money(sum(flt(r.insurance_amount) for r in self.invoice_items))
        self.copay_amount = bm.money(sum(flt(r.copay_amount) for r in self.invoice_items))
        self.patient_responsibility = bm.money(self.total_amount - self.insurance_coverage)
        self.outstanding_amount = bm.money(self.patient_responsibility - flt(self.paid_amount))
        self.insurance_approved_amount = flt(self.insurance_approved_amount)

    def apply_capitation(self, policy):
        """A capitated policy's primary-care lines are not billed to the HMO per item: the patient pays only their co-payment, and the rest is recorded as the cost of capitated care.
        (amount is recomputed from the rate on every save, so this can be applied again safely)."""
        for row in self.invoice_items:
            row.capitation_amount = 0
            if policy and policy.get("capitated") and row.kind in policy.get("capitated_kinds", ()) and flt(row.amount) > 0:
                keep = bm.money(flt(row.amount) * flt(policy.get("copay_percentage")) / 100)
                row.capitation_amount = bm.money(flt(row.amount) - keep)
                row.amount = keep
                row.tax_amount = bm.money(keep * flt(row.tax_rate) / 100)
                row.total_amount = bm.money(keep + row.tax_amount)

    def hmo_line_rules(self, policy, on):
        """The base lines for the cover split, with the HMO's rules applied: what the plan excludes, what needs authorisation, per-service co-pays and limits, the drug formulary,
        and which approval covers each line (with the amount still available on it)."""
        lines = [{"net": r.amount, "tax": 0, "category": r.kind, "requires_authorization": cint(r.requires_authorization), "capitated": bool(flt(r.capitation_amount))} for r in self.invoice_items]
        auth_remaining = {}
        if not policy or not policy.get("name"):
            return lines, auth_remaining
        plan, auths = hmo.plan_for_policy(policy["name"]), hmo.prefetch_authorizations(self.patient)
        since = host.db.get_value("Health Insurance Policy", policy["name"], "start_date") or add_days(on, -365)
        episode = {"admission": self.admission, "encounter": self.encounter, "emergency_visit": self.emergency_visit}
        for row, line in zip(self.invoice_items, lines):
            keys = []
            row.plan_rule = None
            if plan:
                rule = hmo.plan_rule(plan["rules"], row.kind, row.item_key)
                if rule:
                    row.plan_rule = rule["rule"]
                    if rule["rule"] == "Excluded":
                        line["plan_excluded"] = _("{0} is excluded by the plan").format(row.item_key or row.kind)
                    elif rule["rule"] == "Needs Authorization":
                        line["requires_authorization"] = True
                    elif rule["rule"] == "Limited" and flt(rule.get("limit_amount")):
                        k = f"limit|{row.kind}|{hmo._norm(rule.get('item'))}"
                        auth_remaining.setdefault(k, max(0.0, flt(rule["limit_amount"]) - hmo.rule_used(policy["name"], row.kind, rule.get("item"), since)))
                        keys.append(k)
                    if rule.get("copay_percentage") not in (None, ""):
                        line["copay_override"] = flt(rule["copay_percentage"])
                if row.kind == "Pharmacy":
                    status, why = hmo.formulary_decision(plan["formulary"], row.item_key, plan["formulary_enforced"])
                    if status == "Excluded":
                        line["plan_excluded"] = why or _("{0} is excluded from the formulary").format(row.item_key)
                    elif status == "Needs Authorization":
                        line["requires_authorization"] = True
            m = hmo.match_authorization(auths, row.kind, row.item_key, on, episode)
            if m:
                line["authorized"] = True
                row.authorization, row.authorization_item = m["auth"], m["item"]
                if m["cap_key"]:
                    auth_remaining.setdefault(m["cap_key"], m["remaining"])
                    keys.append(m["cap_key"])
                if not self.authorization_number and m.get("code"):
                    self.authorization_number = m["code"]
            else:
                row.authorization = row.authorization_item = None
            if keys:
                line["auth_cap_keys"] = keys
        return lines, auth_remaining

    def check_hmo_verification(self):
        """An HMO bill is not issued unless the enrollee was verified (and referred, where the HMO requires it). A billing officer may override with a reason."""
        problem = hmo.verification_problem(self.patient, self.invoice_date)
        if not problem:
            v = hmo.latest_verification(self.patient, self.health_insurance_policy, self.invoice_date)
            self.hmo_verification = v.name if v else None
            return
        by = self.verification_override_by
        if (self.verification_override_reason or "").strip() and by and by not in (self.owner, host.session.user) and policy.can("verification.override", by):
            return
        host.throw(_("{0} Verify the enrollee, or have a billing officer approve issuing without it (give a reason and the approver).").format(problem), title=_("HMO verification"))

    def check_discount(self):
        limit = billing.cfg("max_discount_without_approval", 5)
        if not bm.discount_needs_approval(self.discount_amount, self.subtotal, limit):
            return
        if not strip_html(self.discount_reason or "").strip():
            host.throw(_("A discount above {0}% needs a reason.").format(flt(limit)))
        if not self.approved_by:
            host.throw(_("A discount above {0}% needs a second person's approval.").format(flt(limit)))
        if self.approved_by in (self.owner, host.session.user) and not policy.is_system_manager():
            host.throw(_("The discount must be approved by someone other than the person who gave it."))
        if not policy.can("discount.approve", self.approved_by):
            host.throw(_("{0} cannot approve discounts.").format(self.approved_by))

    # ---- lifecycle -----------------------------------------------------------------------------------------
    def check_stock_lines(self):
        """A stock medicine is billed from the dispensing that issues it (which also takes it out of ERP stock), never typed in: that would sell stock that never left, or twice."""
        for r in self.invoice_items:
            if ledger.integrated() and r.item_code and r.reference_doctype not in ("Pharmacy Dispensing", "Patient Immunization Record", "Supply Consumption") and cint(host.db.get_value("Inventory Item", r.item_code, "is_stock_item")):
                host.throw(_("Row {0}: {1} is a stock item. Bill it by dispensing it or recording its use (that issues the stock and adds this line); do not type it here.").format(r.idx, r.item_name or r.item_code))

    def before_submit(self):
        self.price_lines()
        self.apply_cover()
        self.check_discount()
        self.check_stock_lines()
        if self.health_insurance_policy:
            # lock the policy and re-work the cover with the benefit left AT THIS MOMENT, so two bills issued together cannot both spend the same remaining benefit
            billing.refresh_utilisation(self.health_insurance_policy)
            self.price_lines()
            self.apply_cover()
        if self.health_insurance_policy and flt(self.insurance_coverage) > 0:
            self.check_hmo_verification()
        if flt(self.total_amount) < 0:
            host.throw(_("An invoice cannot be negative."))
        missing = [label for field, label in (("income_account", _("Default Income Account")), ("receivable_account", _("Patient & Insurer Receivable Account")), ("default_customer_group", _("Customer Group for Patients and Insurers"))) if not billing.cfg(field)]
        if ledger.integrated() and missing:
            host.throw(_("Set {0} in CareMatrix Settings before invoicing.").format(", ".join(missing)))
        if ledger.integrated() and cint(billing.cfg("tax_applicable", 0)) and flt(self.tax_amount) and not billing.cfg("tax_account"):
            host.throw(_("Set the Tax Account in CareMatrix Settings."))
        self.invoice_status = "Submitted"

    def on_submit(self):
        self.create_accounting_documents()
        billing.refresh_utilisation(self.health_insurance_policy)
        for auth in {r.authorization for r in self.invoice_items if r.authorization}:
            hmo.refresh_authorization_usage(auth)  # the HMO is billed up to what it approved: keep the balance on each approval current
        for row in self.invoice_items:
            host.db.set_value("Patient Invoice Item", row.name, "billing_status", "Billed")
        billing.sync_invoice_payment(self.name)

    def create_accounting_documents(self):
        from carematrix.erp_invoice_source import patient_rows
        tax_account, cost_center, default_income, accounts = billing.cfg("tax_account"), billing.cfg("cost_center"), billing.cfg("income_account"), billing.invoice_accounts()
        pending = []
        for side, field in (("patient", "sales_invoice"), ("insurer", "insurer_sales_invoice")):
            rows, tax = patient_rows(self, side)
            if not rows:
                continue
            customer = billing._customer_for_patient(self.patient) if side == "patient" else billing.customer_for_insurer(self.insurance_company)
            si, submitted = ledger.raise_invoice(customer=customer, invoice_date=self.invoice_date, due_date=self.due_date, currency=self.currency, rows=rows, tax_total=tax,
                reference=self.name, source=(self.doctype,self.name), narration=_("Patient Invoice {0}").format(self.name), tax_account=tax_account, cost_centre=cost_center, accounts=accounts, default_account=default_income)
            self.db_set(field, si)
            if not submitted:
                pending.append(si)
            if side == "patient":
                self.db_set("customer", customer)
                self.apply_deposit(si, customer) if submitted else None
        if pending:
            billing.notify_billing(self.name, _("Sales Invoice {0} is waiting for approval in the accounts. It will be posted once approved.").format(", ".join(pending)))

    def apply_deposit(self, sales_invoice, customer):
        """Money the patient paid in advance settles their share of the bill, up to what they owe."""
        owed = ledger.outstanding(sales_invoice)
        amount = min(billing.deposit_balance(self.patient), owed)
        if amount > 0.005:
            _name, ok = ledger.apply_deposit(customer=customer, invoice=sales_invoice, amount=amount, on=self.invoice_date, currency=self.currency,
                                             narration=_("Deposit applied to invoice {0}").format(self.name), source=(self.doctype,self.name))
            if ok:
                self.db_set("advance_applied", bm.money(amount))
            else:
                billing.notify_billing(self.name, _("Deposit remains unapplied: controlled noncash allocation required."))

    def before_cancel(self):
        if self.insurance_claim and host.db.get_value("Insurance Claim", self.insurance_claim, "claim_status") not in (None, "Draft", "Denied"):
            host.throw(_("Claim {0} has been filed on this invoice. Deal with the claim before cancelling the invoice.").format(self.insurance_claim))
        if not strip_html(self.cancel_reason or "").strip():
            host.throw(_("Give the reason for cancelling this invoice."))

    def on_cancel(self):
        for field in ("insurer_sales_invoice", "sales_invoice"):
            si = self.get(field)
            if si:
                ledger.cancel("Sales Invoice", si)  # VeloraERP releases the receipts that settled it
        billing.refresh_utilisation(self.health_insurance_policy)  # this invoice is already cancelled, so it no longer counts
        for auth in {r.authorization for r in self.invoice_items if r.authorization}:
            hmo.refresh_authorization_usage(auth)
        self.db_set({"invoice_status": "Cancelled", "payment_status": "Unpaid"})
        for row in self.invoice_items:
            host.db.set_value("Patient Invoice Item", row.name, "billing_status", "Cancelled")

    @host.whitelist()
    def create_claim(self):
        """Open the insurance claim for this invoice's insurer share."""
        self.check_permission("write")
        from carematrix.carematrix.doctype.insurance_claim.insurance_claim import claim_from_invoice

        return claim_from_invoice(self.name)


def mark_overdue_invoices():
    """Daily: an invoice past its due date with money outstanding is Overdue."""
    for name in host.get_all("Patient Invoice", filters={"docstatus": 1, "invoice_status": ["in", ["Submitted", "Partially Paid"]], "due_date": ["<", nowdate()]}, pluck="name"):
        billing.sync_invoice_payment(name)


SERVICE_KIND = {"Consultation": "Consultation", "Procedure": "Procedure", "Surgery": "Procedure", "Therapeutic": "Procedure", "Laboratory": "Laboratory", "Radiology": "Radiology", "Diagnostic": "Radiology",
    "Pharmacy": "Pharmacy", "Accommodation": "Room"}


@host.whitelist()
def get_service_price(service, insurer=None, kind="Service"):
    """The rate for a catalogue service (the insurer's price list first), with the VeloraERP item and billing flags a line needs."""
    host.has_permission("Patient Invoice", "read", throw=True)
    rate, where = billing.price_for(kind, service, insurer)
    svc = host.db.get_value("Healthcare Service", service, ["service_name", "service_category", "requires_preauthorization", "taxable", "tax_rate"], as_dict=True) if kind == "Service" else None
    name = svc.service_name if svc else service
    return {"rate": rate, "price_list": where, "item_code": billing.ensure_item("Service", service, name), "item_name": name, "kind": SERVICE_KIND.get(svc.service_category, "Other") if svc else kind,
        "requires_authorization": cint(svc.requires_preauthorization) if svc else 0, "taxable": cint(svc.taxable) if svc else 0, "tax_rate": flt(svc.tax_rate) if svc else 0}


@host.whitelist()
def record_payment(invoice, amount, mode_of_payment, reference=None):
    """Receive a payment against this invoice (creates the Payment record, which posts the Receipt)."""
    host.has_permission("Patient Payment", "create", throw=True)
    inv = host.db.get_value("Patient Invoice", invoice, ["patient", "outstanding_amount", "docstatus"], as_dict=True)
    if not inv or inv.docstatus != 1:
        host.throw(_("Only a submitted invoice can be paid."))
    pay = host.get_doc({"doctype": "Patient Payment", "patient": inv.patient, "invoice": invoice, "payment_date": nowdate(), "payment_amount": flt(amount), "mode_of_payment": mode_of_payment,
        "payment_category": "Patient Payment", "payment_type": "Full Payment" if flt(amount) >= flt(inv.outstanding_amount) else "Partial Payment", "transaction_id": reference})
    pay.insert()
    pay.submit()
    return pay.name
