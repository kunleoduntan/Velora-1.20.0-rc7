"""Auditable allocation of posted cash, including native advance-liability transfers."""
from decimal import Decimal
from sqlalchemy import select, update, func
from velora import Document, db, get_doc, throw
from velora.db.tables import get_table
from velora.permissions import field_access
from velora.exceptions import PermissionDenied
from velora_erp.finance.source_documents import validate_approval_transition, ensure_approved, decimal_amount
from velora_erp.finance.invoice_settlement import status_for
from velora_erp.finance.multicurrency import base_currency
from velora_erp.finance.engine import _resolve_period


def D(value):
    return Decimal(str(value or 0))


def _read(kind, name, fields, lock):
    # The initiating user must have document and field read access, even though
    # this service owns the derived invoice balance update.
    if any(field_access(kind, f) == 'hidden' for f in fields):
        raise PermissionDenied('Settlement source fields are restricted.')
    if lock:
        t = get_table(kind)
        db.conn().execute(select(t.c.name).where(t.c.name == name).with_for_update()).first()
    return get_doc(kind, name)


class UnappliedSettlement(Document):
    def _references(self):
        if self.receipt and self.sales_invoice and not self.payment and not self.purchase_invoice:
            return 'Receipt', self.receipt, 'Sales Invoice', self.sales_invoice, 'Customer', 'Credit', 'Customer Receipt'
        if self.payment and self.purchase_invoice and not self.receipt and not self.sales_invoice:
            return 'Payment', self.payment, 'Purchase Invoice', self.purchase_invoice, 'Supplier', 'Debit', 'Supplier Payment'
        throw('Select one receipt and sales invoice, or one payment and purchase invoice.')

    def _check(self, lock=False):
        kind, cash, ikind, invoice, party_type, side, purpose = self._references()
        # Acquire period locks before source rows, as in allocation cancellation.
        if not self.settlement_date:
            throw("Settlement date is required.")
        _resolve_period(self.settlement_date)
        c = _read(kind,cash,('docstatus','currency','exchange_rate','posting_date','purpose','lines','posting_batch','cash_account'),lock)
        i = _read(ikind,invoice,('docstatus','party','currency','exchange_rate','posting_date','grand_total','amount_settled','posting_batch'),lock)
        advance = kind=='Receipt' and c.purpose=='Customer Advance'
        if c.docstatus != 1 or i.docstatus != 1 or not c.posting_batch or not i.posting_batch or (c.purpose != purpose and not advance):
            throw('Select a submitted, posted cash voucher of the correct purpose and a submitted, posted invoice.')
        currency = base_currency()
        if c.currency != currency or i.currency != currency or D(c.exchange_rate) != 1 or D(i.exchange_rate) != 1:
            throw('Subsequent allocation currently supports base-currency vouchers only.')
        if not self.settlement_date or self.settlement_date < max(c.posting_date,i.posting_date):
            throw('Settlement date cannot precede either source posting date.')
        amount=decimal_amount(self.amount,'Settlement amount')
        if amount <= 0:
            throw('Settlement amount must be positive.')
        if any(field_access(kind+' Line',f)=='hidden' for f in ('party_type','party','account','entry_side','amount','allocation_amount','invoice_reference')):
            raise PermissionDenied('Cash voucher allocation details are restricted.')
        g = get_table('Account Ledger Record')
        # Determine the historical control account from the posted invoice, not a mutable party master.
        def net_for(batch):
            return dict(db.conn().execute(select(g.c.account,func.sum(g.c.base_debit-g.c.base_credit)).where(g.c.posting_batch==batch,g.c.party_type==party_type,g.c.party==i.party).group_by(g.c.account)).all())
        invoice_gl={a:D(n) for a,n in net_for(i.posting_batch).items() if D(n)}
        expected_invoice=D(i.grand_total)*(1 if side=='Credit' else -1)
        if len(invoice_gl)!=1 or next(iter(invoice_gl.values()),None)!=expected_invoice:
            throw('Invoice control-account posting is ambiguous; investigate before applying cash.')
        account=next(iter(invoice_gl))
        self.advance_account = None
        self.posting_batch = None
        if advance:
            from velora_erp.finance.receipt_refunds import validate_advance_evidence
            if len(c.lines)!=1:
                throw('Advance application requires a single customer advance line.')
            a=c.lines[0]
            if a.party_type!='Customer' or a.party!=i.party or a.entry_side!='Credit' or a.account==account or a.invoice_reference or D(a.allocation_amount):
                throw('Advance must belong to the invoiced customer and match the original unapplied liability account.')
            if field_access('Receipt','total_amount')=='hidden':
                raise PermissionDenied('Receipt amount is restricted.')
            if D(c.total_amount)!=D(a.amount):
                throw('Advance amount disagrees with its original receipt.')
            from velora_erp.finance.external_advance_sources import check_use
            check_use(c, 'apply', self, i)
            original=validate_advance_evidence(c,a,amount,self.settlement_date)
            invoice_rows=db.conn().execute(select(g).where(g.c.posting_batch==i.posting_batch,g.c.source_doctype==ikind,g.c.source_name==invoice,g.c.account==account,g.c.party_type=='Customer',g.c.party==i.party)).mappings().all()
            if len(invoice_rows)!=1 or invoice_rows[0]['root_type_snapshot']!='Asset' or D(invoice_rows[0]['base_debit'])!=D(i.grand_total) or D(invoice_rows[0]['base_credit']):
                throw('Advance application requires one verified original receivable posting; investigate before applying cash.')
            # Only immutable, original attribution is carried forward; no new allocation is guessed.
            keys=('cost_centre','dimensions','project','business_unit','branch')
            self.flags.advance_dimensions={k:original[k] for k in keys if original[k] is not None}
            self.flags.invoice_dimensions={k:invoice_rows[0][k] for k in keys if invoice_rows[0][k] is not None}
            self.advance_account=a.account
        matching=[l for l in c.lines if l.party_type==party_type and l.party==i.party and l.account==(self.advance_account or account)]
        if not matching or any((l.entry_side or side)!=side for l in matching):
            throw('Cash voucher does not have an unambiguous matching party/control-account line.')
        gross=sum((D(l.amount) for l in matching),Decimal(0))
        allocated=sum((D(l.allocation_amount) for l in matching),Decimal(0))
        if D(net_for(c.posting_batch).get(self.advance_account or account)) != gross*(-1 if side=='Credit' else 1):
            throw('Cash control-account posting disagrees with the source lines.')
        t=get_table(self.doctype); field=t.c.receipt if kind=='Receipt' else t.c.payment
        q=select(func.sum(t.c.amount)).where(field==cash,t.c.docstatus==1,t.c.name!=self.name)
        if not advance:
            q=q.where(t.c.party==i.party,t.c.account==account)
        prior=D(db.conn().execute(q).scalar())
        from velora_erp.finance.receipt_refunds import reserved_refunds
        available=gross-allocated-prior-(reserved_refunds(cash) if kind=="Receipt" else Decimal(0))
        outstanding=D(i.grand_total)-D(i.amount_settled)
        if amount>available or amount>outstanding:
            throw(f'Settlement exceeds available unapplied cash ({available}) or invoice outstanding ({outstanding}).')
        self.party,self.account,self.currency=i.party,account,currency
        self.available_before,self.outstanding_before=available,outstanding
        return i

    def validate(self):
        validate_approval_transition(self)
        if self.docstatus==0:
            self._check()

    def before_submit(self):
        ensure_approved(self,required=True)
        self._check(lock=True)

    def on_submit(self):
        _,_,ikind,invoice,_,_,_=self._references()
        if self.advance_account:
            from velora_erp.finance.engine import post_financial_transaction
            from velora_erp.finance.doctype._utils import db_update
            batch=post_financial_transaction(source_doctype=self.doctype,source_name=self.name,posting_date=self.settlement_date,currency=self.currency,lines=[
                {'account':self.advance_account,'debit':self.amount,'party_type':'Customer','party':self.party,'line_description':'Apply verified customer advance','external_reference':self.receipt,'settlement_reference':invoice,**self.flags.advance_dimensions},
                {'account':self.account,'credit':self.amount,'party_type':'Customer','party':self.party,'line_description':'Settle customer invoice from advance','external_reference':self.receipt,'settlement_reference':invoice,**self.flags.invoice_dimensions},
            ])
            db_update(self,posting_batch=batch.name)
        t=get_table(ikind)
        balance=D(self.outstanding_before)-D(self.amount)
        total=D(db.conn().execute(select(t.c.grand_total).where(t.c.name==invoice)).scalar())
        settled=total-balance
        db.conn().execute(update(t).where(t.c.name==invoice).values(amount_settled=settled,payment_status=status_for(total,settled)))

    def before_cancel(self):
        if self._old.get('advance_account') or self._old.get('posting_batch'):
            if any(getattr(self,k)!=self._old[k] for k in ('receipt','sales_invoice','payment','purchase_invoice','party','account','advance_account','amount','settlement_date','posting_batch','currency')):
                throw('Advance settlement cancellation source fields have changed.')
        _resolve_period(self.settlement_date)
        kind,cash,ikind,invoice,_,_,_=self._references()
        c=_read(kind,cash,('docstatus',),True)
        i=_read(ikind,invoice,('docstatus','grand_total','amount_settled'),True)
        if c.docstatus!=1 or i.docstatus!=1 or D(i.amount_settled)<D(self.amount):
            throw('Source allocation is inconsistent; investigate before cancellation.')
        if self.advance_account or self.posting_batch:
            from velora_erp.finance.advance_reversal import reverse_utilisation
            reverse_utilisation(self)

    def on_cancel(self):
        _,_,ikind,invoice,_,_,_=self._references()
        t=get_table(ikind)
        total,settled=db.conn().execute(select(t.c.grand_total,t.c.amount_settled).where(t.c.name==invoice)).one()
        settled=D(settled)-D(self.amount)
        db.conn().execute(update(t).where(t.c.name==invoice).values(amount_settled=settled,payment_status=status_for(total,settled)))
