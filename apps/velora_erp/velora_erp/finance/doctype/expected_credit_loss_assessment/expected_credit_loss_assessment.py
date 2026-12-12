"""IFRS 9 simplified approach: a lifetime expected-loss provision matrix applied to the ageing of receivables.

The assessment measures the allowance that should exist, compares it with the allowance already in the ledger, and posts only the difference
(a charge, or a release when the matrix needs less). Receivables are read from submitted sales invoices, in the base currency at the booked rate."""
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from velora import Document, db, throw
from sqlalchemy import select
from velora.db.tables import get_table
from velora_erp.finance.ageing import ageing_bucket
from velora_erp.finance.doctype._utils import db_update
from velora_erp.finance.engine import get_account_balance, post_financial_transaction
from velora_erp.finance.source_documents import ensure_approved, finance_settings, validate_approval_transition
from velora_erp.finance.validation import row

BUCKETS = ("Not Due", "1-30 Days", "31-60 Days", "61-90 Days", "Over 90 Days")


def D(v):
    return Decimal(str(v or 0))


def receivable_exposure(as_of) -> dict[str, Decimal]:
    out = {b: Decimal(0) for b in BUCKETS}
    as_of = as_of if isinstance(as_of, date) else date.fromisoformat(str(as_of)[:10])
    if as_of > date.today():
        throw("Future credit loss assessment is not supported.")
    base = finance_settings()["base_currency"]
    table = get_table('Sales Invoice')
    receipt = get_table('Receipt')
    allocation = get_table('Unapplied Settlement')
    tax = get_table('Tax Journal')
    from sqlalchemy import func
    with db.transaction() as conn:
        # Cancellation history is not a dated event stream. Fail closed rather than
        # infer whether a cancelled document existed at the historical cutoff.
        if as_of < date.today():
            for t, day in ((table, table.c.posting_date), (receipt, receipt.c.posting_date), (allocation, allocation.c.settlement_date), (tax, tax.c.posting_date)):
                if conn.execute(select(t.c.name).where(t.c.docstatus==2, day<=as_of).limit(1)).first():
                    throw('Historical dated exposure requires cancellation history review.')
        rows = conn.execute(select(table).where(table.c.docstatus==1,table.c.posting_date<=as_of).order_by(table.c.name).limit(100001)).mappings().all()
        if len(rows)>100000:
            throw('Exposure exceeds assessment capacity; no partial calculation permitted.')
        # Reconstruct both the current allocation total and the cutoff total.
        # Compare the former with the persisted invoice balance to detect missing sources.
        totals = {}
        for parent, child, amount, day, conditions in (
            (receipt, get_table('Receipt Line'), 'allocation_amount', receipt.c.posting_date, [receipt.c.purpose=='Customer Receipt', receipt.c.allocation_status=='Applied']),
            (tax, get_table('Tax Journal Line'), 'wht_amount', tax.c.posting_date, []),
        ):
            q = select(child.c.invoice_reference, day, func.sum(child.c[amount])).select_from(parent.join(child, child.c.parent==parent.c.name)).where(parent.c.docstatus==1, child.c.party_type=='Customer', child.c.invoice_reference.is_not(None), *conditions).group_by(child.c.invoice_reference,day).limit(100001)
            entries = conn.execute(q).all()
            if len(entries)>100000:
                throw('Settlement history exceeds assessment capacity.')
            for name, when, value in entries:
                if name:
                    totals.setdefault(name, []).append((when,D(value)))
        entries = conn.execute(select(allocation.c.sales_invoice,allocation.c.settlement_date,func.sum(allocation.c.amount)).where(allocation.c.docstatus==1,allocation.c.sales_invoice.is_not(None)).group_by(allocation.c.sales_invoice,allocation.c.settlement_date).limit(100001)).all()
        if len(entries)>100000:
            throw('Settlement history exceeds assessment capacity.')
        for name, when, value in entries:
            totals.setdefault(name, []).append((when,D(value)))
    for r in rows:
        history = totals.get(r['name'], [])
        if any(when is None or when < r['posting_date'] or value < 0 for when,value in history):
            throw(f"Invoice {r['name']} has invalid dated settlement evidence.")
        if sum((value for _,value in history),Decimal(0)) != D(r['amount_settled']):
            throw(f"Invoice {r['name']} settlement history does not reconcile.")
        open_ = D(r['grand_total']) - sum((value for when,value in history if when<=as_of),Decimal(0))
        if open_ < 0:
            throw(f"Invoice {r['name']} is over-settled.")
        if open_ == 0:
            continue
        if r['currency'] != base or D(r['exchange_rate']) != 1:
            throw(f"Invoice {r['name']} has foreign currency exposure; independently supported carrying value required.")
        due = r['due_date'] if isinstance(r['due_date'], date) else date.fromisoformat(str(r['due_date'])[:10])
        out[ageing_bucket((as_of - due).days)] += open_
    return out


def _account(name, root):
    a = row("Account", name, "name", "root_type", "disabled", "account_type", "is_group")
    if not a or a["disabled"] or a["is_group"]:
        throw(f"Account {name!r} does not exist or is disabled.")
    if root == "Asset" and a["account_type"] != "LOSS_ALLOWANCE":
        throw("Use a dedicated Loss Allowance account.")
    if a["root_type"] != root:
        throw(f"Account {name} must be a {root} account.")


class ExpectedCreditLossAssessment(Document):
    def validate(self):
        if self.docstatus == 0:
            self._calculate()
        validate_approval_transition(self)

    def _calculate(self):
        _account(self.expense_account, "Expense")
        _account(self.allowance_account, "Asset")
        exposure = receivable_exposure(self.assessment_date)
        if not (self.narration or '').strip():
            throw('Document the loss rate methodology and supporting evidence in Narration.')
        bands = self.bands or []
        rates = {b.bucket: D(b.loss_rate) for b in bands}
        if len(rates)!=len(bands) or set(rates)-set(BUCKETS):
            throw('Duplicate or unsupported loss rate bucket.')
        if set(rates)!=set(BUCKETS) or any(b.loss_rate is None for b in bands):
            throw('Enter an explicit loss rate for every ageing bucket; a missing rate is not zero.')
        for b, r in rates.items():
            if not r.is_finite() or r < 0 or r > 100:
                throw(f"Loss rate for {b} must be between 0 and 100 percent.")
        self.set("bands", [])
        required = total = Decimal(0)
        for b in BUCKETS:
            loss = (exposure[b] * rates.get(b, Decimal(0)) / 100).quantize(Decimal("0.01"), ROUND_HALF_UP)
            self.append("bands", {"bucket": b, "loss_rate": rates.get(b, Decimal(0)), "exposure": exposure[b], "expected_loss": loss})
            required += loss
            total += exposure[b]
        self.total_exposure, self.required_allowance = total, required
        self.existing_allowance = -D(get_account_balance(self.allowance_account, as_of=self.assessment_date))      # a credit balance is a positive allowance
        if self.existing_allowance < 0:
            throw("Loss allowance has a debit balance; investigate before assessment.")
        self.adjustment = required - D(self.existing_allowance)
        if self.adjustment == 0:
            throw("The allowance already equals the expected credit loss; there is nothing to post.")

    def before_submit(self):
        ensure_approved(self, required=True)
        from velora_erp.finance.engine import _resolve_period
        _resolve_period(self.assessment_date)
        _account(self.expense_account, "Expense")
        _account(self.allowance_account, "Asset")
        exposure = receivable_exposure(self.assessment_date)
        if len(self.bands)!=len(BUCKETS) or {b.bucket for b in self.bands}!=set(BUCKETS):
            throw('Incomplete assessment bands; recalculate and obtain approval.')
        if any(exposure[b.bucket]!=D(b.exposure) or b.loss_rate is None or not D(b.loss_rate).is_finite() or not 0<=D(b.loss_rate)<=100 for b in self.bands):
            throw('Receivable exposure or loss rate changed; recalculate and obtain approval.')
        required = sum(((exposure[b.bucket] * D(b.loss_rate) / 100).quantize(Decimal("0.01"), ROUND_HALF_UP) for b in self.bands), Decimal(0))
        if required != D(self.required_allowance) or D(self.adjustment) != required-D(self.existing_allowance) or sum(exposure.values()) != D(self.total_exposure) or -D(get_account_balance(self.allowance_account, as_of=self.assessment_date)) != D(self.existing_allowance):
            throw("Receivables or the allowance changed after this assessment was calculated. Save it again to recalculate, then submit.")

    def on_submit(self):
        s = finance_settings()
        amount = abs(D(self.adjustment))
        charge = D(self.adjustment) > 0
        lines = [{"account": self.expense_account if charge else self.allowance_account, "debit": amount, "credit": 0, "line_description": "Expected credit loss"},
                 {"account": self.allowance_account if charge else self.expense_account, "debit": 0, "credit": amount, "line_description": "Expected credit loss"}]
        b = post_financial_transaction(source_doctype=self.doctype, source_name=self.name, posting_date=self.assessment_date, currency=(s["base_currency"] or "").upper(), exchange_rate=1, lines=lines,
                                       posting_event="Original", remarks=self.narration or f"Expected credit loss assessment {self.name}", idempotency_key=f"ecl:{self.name}")
        db_update(self, posting_batch=b.name, status="Posted")

    def before_delete(self):
        if self.docstatus == 1:
            throw("A submitted assessment cannot be deleted; cancel it instead.")


def on_cancelled(doc, report):
    db_update(doc, status="Cancelled")
