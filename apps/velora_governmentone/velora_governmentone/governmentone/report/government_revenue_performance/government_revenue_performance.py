"""Actual revenue from native GL, with explicit unallocated remainder."""
from collections import defaultdict
from decimal import Decimal
from sqlalchemy import select,func
from velora import get_doc,throw
from velora.db import transaction,conn
from velora.db.tables import get_table
from velora.permissions import get_session
from velora.exceptions import PermissionDenied
from velora.reporting import Column,ReportBuilder
from velora_governmentone.ledger import submitted,lock_year
from velora_governmentone.revenue_treasury import revenue_activity
from velora_governmentone.erp_integration import dec


def execute(filters):
    if get_session().user!='Administrator': raise PermissionDenied('Government Revenue Performance is Administrator-only during alpha.')
    year=filters['fiscal_year']; mda=filters.get('mda'); fy=get_doc('Financial Year',year)
    if mda: get_doc('MDA',mda)
    dims=['mda','fund','programme','account']
    rb=ReportBuilder('Government Revenue Performance',[Column(k,k.title()) for k in dims]+[Column('estimate','Approved annual estimate','Currency'),Column('actual','Actual GL revenue','Currency'),Column('variance','Actual less annual estimate','Currency')],subtitle='Whole fiscal year, active ledger; source-linked attribution plus unallocated GL remainder')
    plans=defaultdict(Decimal); actual=defaultdict(Decimal); allocated=defaultdict(Decimal)
    with transaction():
        lock_year(year)
        for b in submitted('Revenue Estimate',year):
            for l in b.lines: plans[(b.mda,l.fund or '',l.programme or '',l.account)]+=dec(l.amount)
        for b,receipt,income,_ in revenue_activity(year):
            for a,v in income.items():
                actual[(b.mda,b.fund or '',b.programme or '',a)]+=v
                allocated[a]+=v
        t=get_table('Account Ledger Record')
        # Use immutable posting account classification, not an editable account root.
        query=select(t.c.account,func.sum(t.c.base_credit)-func.sum(t.c.base_debit)).where(t.c.financial_year==year,t.c.root_type_snapshot=='Income',t.c.posting_event!='Opening Balance',t.c.source_doctype!='Year End Close').group_by(t.c.account)
        ledger={a:dec(v) for a,v in conn().execute(query)}
        for a in set(ledger)|set(allocated):
            rest=ledger.get(a,Decimal(0))-allocated[a]
            if rest: actual[('Unallocated','','',a)]+=rest
    for k in sorted(set(plans)|set(actual)):
        if mda and k[0]!=mda: continue
        est=plans[k]; act=actual[k]
        rb.row(dict(zip(dims,k))|{'estimate':est,'actual':act,'variance':act-est},links={'account':{'doctype':'Account','name':k[3]}})
    if rb.rows: rb.total()
    return rb.build(notes=['Actuals include native income postings; unlinked GL activity is explicitly unallocated, not assigned to an MDA by guesswork. Annual estimates are not collection limits. Approved monthly phasing is available in Government Revenue Plan.'])
