"""Receipt-specific refund capacity, shared with noncash settlement."""
from decimal import Decimal
from sqlalchemy import select, func
from velora import db, get_doc, throw
from velora.db.tables import get_table
from velora_erp.finance.multicurrency import base_currency
from velora_erp.finance.engine import _resolve_period, get_account_balance
from velora.permissions import field_access
from velora.exceptions import PermissionDenied


def D(v):
    return Decimal(str(v or 0))


def reserved_refunds(receipt, exclude=None):
    p=get_table('Payment')
    q=select(func.sum(p.c.total_amount)).where(p.c.refund_receipt==receipt,p.c.purpose=='Customer Refund',p.c.docstatus.in_([0,1]))
    if exclude:
        q=q.where(p.c.name!=exclude)
    return D(db.conn().execute(q).scalar())


def refund_source(doc):
    if any(field_access('Receipt', f) == 'hidden' for f in ('purpose','docstatus','posting_batch','posting_date','currency','exchange_rate','total_amount','lines','cash_account')) or any(field_access('Receipt Line',f)=='hidden' for f in ('party_type','party','account','entry_side','amount','invoice_reference','allocation_amount')):
        raise PermissionDenied('Refund source fields are restricted.')
    return get_doc('Receipt', doc.refund_receipt)


def refund_account_role(doc, default):
    if doc.purpose == 'Customer Refund' and getattr(doc,'refund_receipt',None) and refund_source(doc).purpose == 'Customer Advance':
        return 'customer_advance'
    return default


def validate_receipt_refund(doc, lock=False):
    if not doc.refund_receipt:
        return
    if doc.purpose!='Customer Refund':
        throw('Original Refund Receipt is only valid for Customer Refund.')
    if lock:
        _resolve_period(doc.posting_date)
        t=get_table('Receipt')
        db.conn().execute(select(t.c.name).where(t.c.name==doc.refund_receipt).with_for_update()).first()
    r=refund_source(doc)
    if r.docstatus!=1 or not r.posting_batch or r.purpose not in ('Customer Receipt','Customer Advance') or r.currency!=base_currency() or doc.currency!=r.currency or D(r.exchange_rate)!=1 or D(doc.exchange_rate)!=1 or doc.posting_date<r.posting_date:
        throw('Refund requires a posted base-currency customer receipt or advance dated no later than the refund.')
    if len(r.lines)!=1 or len(doc.lines)!=1:
        throw('Receipt-specific refund requires single matching customer lines.')
    a,b=r.lines[0],doc.lines[0]
    if a.party_type!='Customer' or b.party_type!='Customer' or not a.party or a.party!=b.party or a.account!=b.account or a.entry_side!='Credit' or b.entry_side!='Debit' or a.invoice_reference or b.invoice_reference or D(a.allocation_amount) or D(b.allocation_amount) or D(r.total_amount)!=D(a.amount) or D(doc.total_amount)!=D(b.amount):
        throw('Refund must match the original unapplied customer receipt and control account.')
    if r.purpose == 'Customer Advance':
        from velora_erp.finance.external_advance_sources import check_use
        check_use(r, 'refund', doc)
        validate_advance_evidence(r, a, D(b.amount), doc.posting_date)
    t=get_table('Unapplied Settlement')
    used=D(db.conn().execute(select(func.sum(t.c.amount)).where(t.c.receipt==r.name,t.c.docstatus==1)).scalar())
    free=D(a.amount)-used-reserved_refunds(r.name,doc.name)
    if D(b.amount)<=0 or D(b.amount)>free:
        throw(f'Refund exceeds original receipt available balance ({free}).')


def validate_advance_evidence(r, line, amount, posting_date):
    """Reject unsupported reductions before either application or refund consumes an advance."""
    g = get_table('Account Ledger Record')
    rows = db.conn().execute(select(g).where(g.c.posting_batch==r.posting_batch,g.c.source_doctype=='Receipt',g.c.source_name==r.name)).mappings().all()
    gross = D(line.amount)
    liability_rows = [x for x in rows if x['account']==line.account and x['root_type_snapshot']=='Liability' and x['party_type']=='Customer' and x['party']==line.party and D(x['base_debit'])==0 and D(x['base_credit'])==gross]
    if len(rows)!=2 or len(liability_rows)!=1 or not any(x['account']==r.cash_account and not x['party_type'] and not x['party'] and D(x['base_debit'])==gross and D(x['base_credit'])==0 for x in rows):
        throw('Original customer advance posting does not match the receipt; investigate before utilisation.')
    p, t = get_table('Payment'), get_table('Unapplied Settlement')
    reductions = db.conn().execute(select(g).where(g.c.account==line.account,g.c.party_type=='Customer',g.c.party==line.party,g.c.base_debit>0)).mappings().all()
    for x in reductions:
        if x['source_doctype']=='Payment':
            known = db.conn().execute(select(p.c.name).where(p.c.name==x['source_name'],p.c.posting_batch==x['posting_batch'],p.c.purpose=='Customer Refund',p.c.refund_receipt.isnot(None),p.c.docstatus.in_([1,2]),p.c.total_amount==x['base_debit'])).first()
        elif x['source_doctype']=='Unapplied Settlement':
            known = db.conn().execute(select(t.c.name).where(t.c.name==x['source_name'],t.c.posting_batch==x['posting_batch'],t.c.receipt.isnot(None),t.c.party==line.party,t.c.advance_account==line.account,t.c.docstatus.in_([1,2]),t.c.amount==x['base_debit'])).first()
        else:
            known = None
        if not known:
            throw('Customer advance account has unallocated liability reductions; reconcile before utilisation.')
        source_table=p if x['source_doctype']=='Payment' else t
        ref=source_table.c.refund_receipt if x['source_doctype']=='Payment' else source_table.c.receipt
        status, original_receipt=db.conn().execute(select(source_table.c.docstatus,ref).where(source_table.c.name==x['source_name'])).one()
        if status==2:
            from velora_erp.finance.advance_reversal import verify_pair
            reversal=verify_pair(x['source_doctype'],x['source_name'],x['posting_batch'])
            if original_receipt==r.name:
                batch=get_table('Financial Posting Batch')
                reversal_date=db.conn().execute(select(batch.c.posting_date).where(batch.c.name==reversal)).scalar_one()
                if posting_date<reversal_date:
                    throw('Cannot reuse a reversed advance amount before its reversal posting date.')
    liability=-get_account_balance(line.account,party_type='Customer',party=line.party,as_of=posting_date)
    current=-get_account_balance(line.account,party_type='Customer',party=line.party)
    if amount>min(liability,current):
        throw('Utilisation exceeds the posted customer advance liability balance.')
    return liability_rows[0]
