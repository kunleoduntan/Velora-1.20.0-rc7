"""Read-only payment-document versus GL audit for a selected statutory liability.
Does not infer the statutory liability or certify that an authority received funds.
"""
from collections import defaultdict
from datetime import date
from decimal import Decimal
from sqlalchemy import select, func
from velora import db, get_doc, throw
from velora.db.tables import get_table
from velora.reporting import Column, ReportBuilder
from velora_erp.finance.reconciliation_history import require_admin
from velora_erp.finance.source_documents import finance_settings


def D(v):
    return Decimal(str(v or 0))


def compare(account, start, end):
    require_admin()
    if not account or not start or not end:
        throw('Select a statutory liability account and date range.')
    try:
        start, end = date.fromisoformat(str(start)), date.fromisoformat(str(end))
    except ValueError:
        throw('Invalid date range.')
    if start > end or end > date.today():
        throw('Select an elapsed date range.')
    a = get_doc('Account', account)
    if a.is_group or a.root_type != 'Liability':
        throw('Select a liability ledger account.')
    base = finance_settings()['base_currency']
    p, l, g = (get_table(k) for k in ('Payment','Payment Line','Account Ledger Record'))
    with db.transaction() as conn:
        sources = conn.execute(select(p.c.name,p.c.posting_date,p.c.currency,p.c.exchange_rate,p.c.purpose,p.c.external_reference,l.c.amount,l.c.entry_side,l.c.settlement_reference).select_from(p.join(l,l.c.parent==p.c.name)).where(p.c.docstatus==1,p.c.posting_date>=start,p.c.posting_date<=end,l.c.account==account).limit(100001)).mappings().all()
        ledger = conn.execute(select(g.c.source_name,func.sum(g.c.base_debit).label('debit'),func.sum(g.c.base_credit).label('credit')).where(g.c.account==account,g.c.source_doctype=='Payment',g.c.posting_date>=start,g.c.posting_date<=end).group_by(g.c.source_name).limit(100001)).mappings().all()
    if len(sources)>100000 or len(ledger)>100000:
        throw('Population exceeds audit capacity; no partial totals returned.')
    groups = defaultdict(list)
    for line in sources: groups[line['name']].append(line)
    actual = {r['source_name']:r for r in ledger}
    rows=[]
    for name in sorted(set(groups)|set(actual)):
        lines=groups[name]; posted=actual.get(name,{}); debit=D(posted.get('debit')); credit=D(posted.get('credit'))
        if not lines:
            rows.append(dict(payment=name,gl_debit=debit,gl_credit=credit,status='Exception',detail='GL payment has no matching submitted payment source line.')); continue
        h=lines[0]; refs=sorted({str(x['settlement_reference']) for x in lines if x['settlement_reference']})
        row=dict(payment=name,date=h['posting_date'],purpose=h['purpose'],reference=h['external_reference'],settlement_reference='; '.join(refs),gl_debit=debit,gl_credit=credit)
        if h['currency']!=base or D(h['exchange_rate'])!=1:
            row.update(status='Unsupported',detail='Foreign currency: independently reconcile conversion and authority receipt.'); rows.append(row); continue
        expected_debit=sum((D(x['amount']) for x in lines if x['entry_side']=='Debit'),Decimal(0))
        expected_credit=sum((D(x['amount']) for x in lines if x['entry_side']=='Credit'),Decimal(0))
        row.update(source_debit=expected_debit,source_credit=expected_credit,difference=(expected_debit-expected_credit)-(debit-credit))
        if name not in actual or expected_debit!=debit or expected_credit!=credit or expected_debit<=0 or expected_credit:
            row.update(status='Exception',detail='Missing or inconsistent liability payment posting; investigate.')
        elif not h['external_reference'] or not refs:
            row.update(status='Evidence missing',detail='Posting matches; record bank and statutory settlement references before sign-off.')
        else:
            row.update(status='Review',detail='Posting matches and references are recorded; independently verify authority receipt and liability period.')
        rows.append(row)
    return rows


def execute(filters=None):
    f=filters or {}; account=f.get('account'); start=f.get('from_date'); end=f.get('to_date')
    rb=ReportBuilder('Statutory Remittance Posting Audit',[Column('payment','Payment'),Column('date','Posting Date','Date'),Column('purpose','Purpose'),Column('reference','Bank Reference'),Column('settlement_reference','Settlement Reference'),Column('source_debit','Source Debit','Currency'),Column('source_credit','Source Credit','Currency'),Column('gl_debit','GL Debit','Currency'),Column('gl_credit','GL Credit','Currency'),Column('difference','Net Difference','Currency'),Column('status','Status'),Column('detail','Review Details')])
    for r in compare(account,start,end): rb.row(r)
    return rb.build(filters=[('Liability Account',account),('From',start),('To',end)],notes=['Read-only comparison of submitted Payment lines and GL movements. Select the relevant PAYE, pension, VAT or WHT liability account. No automatic journals. References are not verified receipts; opening liabilities, statutory assessments, allocations across periods and authority acknowledgements must be independently reconciled.'])
