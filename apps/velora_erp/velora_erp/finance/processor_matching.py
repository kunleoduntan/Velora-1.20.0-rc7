"""Opt-in statement processor adoption; never changes an existing voucher or its ownership."""
from decimal import Decimal
from sqlalchemy import select, func
from velora import db, throw
from velora.db.tables import get_table
from velora.meta.registry import registry
from velora.permissions import has_permission, field_access, row_policy_sql


def find_match(parent,line):
    target=line.direction
    if target not in ('Payment','Receipt') or not str(line.bank_reference or '').strip(): return None
    t=get_table(target)
    # Fail closed if the user cannot see the complete matching population or identifying fields.
    date_field='payment_date' if target=='Payment' else 'receipt_date'
    fields=['name','docstatus','cash_account',date_field,'external_reference','total_amount','currency','exchange_rate','source_doctype','source_document']
    if not has_permission(registry.get(target),'read') or row_policy_sql(target,'read',t) is not None or any(field_access(target,f)=='hidden' for f in fields): return None
    ref=str(line.bank_reference).strip().casefold()
    with db.transaction() as conn:
        rows=conn.execute(select(*(t.c[f] for f in fields)).where(t.c.docstatus.in_([0,1]),t.c.cash_account==parent.bank_account,t.c[date_field]==line.transaction_date,func.lower(func.trim(t.c.external_reference))==ref,t.c.total_amount==line.amount).limit(2)).mappings().all()
        if len(rows)!=1: return None
        v=rows[0]
        if v['docstatus']!=1 or v['currency']!=parent.currency or Decimal(str(v['exchange_rate']))!=Decimal(str(parent.exchange_rate)): return None
        if v['source_doctype']=='Bank Transaction Processor': return None
        l=get_table('Bank Statement Transaction'); p=get_table('Bank Transaction Processor')
        claim=conn.execute(select(l.c.name).select_from(l.join(p,l.c.parent==p.c.name)).where(p.c.docstatus==1,p.c.name!=parent.name,l.c.matched_doctype==target,l.c.matched_document==v['name']).limit(1)).first()
        if claim: return None
        return v['name']


def verify_matches(parent):
    # Same bank lock as voucher generation; recheck within submission transaction.
    t=get_table('Account')
    db.conn().execute(select(t.c.name).where(t.c.name==parent.bank_account).with_for_update()).first()
    seen=set()
    for line in parent.transactions:
        if line.processing_status!='Matched': continue
        name=find_match(parent,line)
        key=(line.direction,name)
        if not parent.match_existing_vouchers or not name or name!=line.matched_document or line.matched_doctype!=line.direction or key in seen:
            throw('Existing voucher match changed or is ambiguous; review the statement again.')
        seen.add(key)
