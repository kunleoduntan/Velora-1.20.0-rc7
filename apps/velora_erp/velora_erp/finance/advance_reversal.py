"""Narrow append-only cancellation for posted customer-advance utilisation.

This is not the ERP-wide cancellation engine. Only simple, base-currency,
non-tax advance applications/refunds may use it. The original batch remains.
"""
from datetime import date
from decimal import Decimal
from sqlalchemy import select
from velora import db, get_doc, throw
from velora.db.tables import get_table
from velora_erp.finance.engine import post_financial_transaction, _resolve_period
from velora_erp.finance.multicurrency import base_currency

KEEP = ('account','party_type','party','cost_centre','dimensions','item','warehouse','asset','project','business_unit','branch','transaction_date','due_date','value_date','external_reference','settlement_reference')
AMOUNTS = ('debit','credit','base_debit','base_credit')
SNAPSHOTS = ('account_code_snapshot','account_name_snapshot','account_group_snapshot','root_type_snapshot','normal_balance_snapshot')

def D(v): return Decimal(str(v or 0))

def key(batch): return f'advance-cancellation:{batch}'

def _evidence(name, kind, source):
    batch = get_doc('Financial Posting Batch',name,ignore_permissions=True)
    if batch.docstatus!=1 or batch.posting_status!='Posted' or batch.source_doctype!=kind or batch.source_name!=source or batch.currency!=base_currency() or batch.base_currency!=batch.currency or D(batch.exchange_rate)!=1 or len(batch.lines)!=2:
        throw('Advance reversal requires a verified two-line posted base-currency batch.')
    g=get_table('Account Ledger Record')
    rows=db.conn().execute(select(g).where(g.c.posting_batch==name)).mappings().all()
    by_line={r['posting_line']:r for r in rows}
    if len(rows)!=2 or len(by_line)!=2:
        throw('Advance reversal ledger evidence does not reconcile.')
    for l in batch.lines:
        r=by_line.get(l.name)
        if not r or r['source_doctype']!=kind or r['source_name']!=source or r['posting_date']!=batch.posting_date or r['posting_event']!=batch.posting_event or r['currency']!=batch.currency or r['base_currency']!=batch.currency or D(r['exchange_rate'])!=1:
            throw('Advance reversal source ledger evidence does not reconcile.')
        if any((getattr(l,k) or None)!=(r[k] or None) for k in KEEP) or any(D(getattr(l,k))!=D(r[k]) for k in AMOUNTS):
            throw('Advance reversal amounts or dimensions do not reconcile.')
        if any(D(getattr(l,k)) for k in ('tax_rate','taxable_amount','tax_amount','base_taxable_amount','base_tax_amount')) or l.tax_code or l.tax_jurisdiction or l.fx_role:
            throw('Advance cancellation requires a non-tax, non-FX original posting.')
        if D(l.debit)!=D(l.base_debit) or D(l.credit)!=D(l.base_credit) or bool(D(l.debit))==bool(D(l.credit)) or min(D(l.debit),D(l.credit))<0:
            throw('Advance cancellation requires exact positive single-sided amounts.')
    if sum(D(l.debit) for l in batch.lines)!=sum(D(l.credit) for l in batch.lines):
        throw('Original advance batch does not balance.')
    return batch,by_line

def verify_pair(kind, source, original):
    b=get_table('Financial Posting Batch')
    names=db.conn().execute(select(b.c.name,b.c.idempotency_key).where(b.c.source_doctype==kind,b.c.source_name==source)).all()
    matches=[n for n,k in names if k==key(original)]
    if len(names)!=2 or len(matches)!=1 or original not in [n for n,k in names]:
        throw('Advance cancellation requires one original and one linked reversal batch.')
    a,ar=_evidence(original,kind,source)
    z,zr=_evidence(matches[0],kind,source)
    if a.posting_event!='Original' or z.posting_event!='Adjustment' or z.posting_date<a.posting_date:
        throw('Advance reversal batch date or event is inconsistent.')
    by_ref={l.source_line_reference:l for l in z.lines}
    for l in a.lines:
        v=by_ref.get(l.name)
        if not v or any((getattr(l,k) or None)!=(getattr(v,k) or None) for k in KEEP) or any(D(getattr(l,k))!=D(getattr(v,j)) for k,j in zip(AMOUNTS,('credit','debit','base_credit','base_debit'))) or any(ar[l.name][k]!=zr[v.name][k] for k in SNAPSHOTS):
            throw('Advance cancellation is not an exact linked reversal of its original evidence.')
    return z.name

def reverse_utilisation(doc):
    # Called only by the source's before_cancel lifecycle, while the database
    # still contains the submitted source. The framework transaction owns all writes.
    old=doc._old
    if doc.doctype not in ('Payment','Unapplied Settlement') or old['docstatus']!=1 or not old.get('posting_batch') or old['posting_batch']!=doc.posting_batch:
        throw('Advance cancellation requires the original submitted posting reference.')
    if not doc.flags.cancellation_reason or doc.flags.cancellation_reason=='No reason supplied':
        throw('Enter the reason for advance cancellation.')
    original=doc.posting_batch
    a,_=_evidence(original,doc.doctype,doc.name)
    _resolve_period(a.posting_date)
    today=date.today()
    if today<a.posting_date:
        throw('Advance cancellation cannot precede its original posting.')
    _resolve_period(today)
    lines=[{**{k:getattr(l,k) for k in KEEP},'debit':l.credit,'credit':l.debit,'base_debit':l.base_credit,'base_credit':l.base_debit,'source_line_reference':l.name,'line_description':f'Cancellation reversal of {original}'} for l in a.lines]
    post_financial_transaction(source_doctype=doc.doctype,source_name=doc.name,posting_date=today,currency=a.currency,lines=lines,posting_event='Adjustment',source_part=f'cancel:{original}',idempotency_key=key(original),remarks=f'Cancellation of {original}: {doc.flags.cancellation_reason}')
    return verify_pair(doc.doctype,doc.name,original)
