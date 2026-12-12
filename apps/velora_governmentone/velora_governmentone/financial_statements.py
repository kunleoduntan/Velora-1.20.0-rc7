"""Preliminary public-sector statements from the authoritative active GL.

No synthetic balancing entries, current master reclassification or claimed IPSAS
compliance. Posted classification snapshots are mandatory for nonzero balances.
"""
from collections import defaultdict
from decimal import Decimal as D
from sqlalchemy import select,func
from velora import get_doc,throw
from velora.db import transaction,conn
from velora.db.tables import get_table
from velora.permissions import get_session
from velora.exceptions import PermissionDenied
from velora.reporting import Column,ReportBuilder
from velora_erp.finance.reporting_provider import check_access

ROOTS=('Asset','Liability','Equity','Income','Expense')

def execute(filters, performance=False):
    if get_session().user!='Administrator': raise PermissionDenied('Government financial statements are Administrator-only during alpha.')
    check_access()
    fy=get_doc('Financial Year',filters['fiscal_year'])
    start,end=fy.start_date,fy.end_date
    title='Government Financial Performance' if performance else 'Government Financial Position'
    rb=ReportBuilder(title,[Column('label','Statement line'),Column('amount','Base currency amount','Currency',total='none')],subtitle='Whole database; active native GL; preliminary presentation')
    with transaction():
        t=get_table('Account Ledger Record')
        totals=defaultdict(D)
        q=select(t.c.root_type_snapshot,func.sum(t.c.base_debit)-func.sum(t.c.base_credit)).where(t.c.posting_date<=end)
        if performance:
            q=q.where(t.c.posting_date>=start,t.c.posting_event!='Opening Balance',t.c.source_doctype!='Year End Close')
        for root,value in conn().execute(q.group_by(t.c.root_type_snapshot)):
            value=D(str(value or 0))
            if root not in ROOTS and value: throw('Nonzero GL amount without recognised posting classification; review source accounting.')
            totals[root]+=value
        if performance:
            values=[('Revenue',-totals['Income']),('Expenses',totals['Expense']),('Surplus / (deficit)',-totals['Income']-totals['Expense'])]
        else:
            assets=totals['Asset']; liabilities=-totals['Liability']; equity=-totals['Equity']; unclosed=-totals['Income']-totals['Expense']; net=assets-liabilities; difference=net-equity-unclosed
            values=[('Assets',assets),('Liabilities',liabilities),('Net assets',net),('Posted equity / net assets',equity),('Unclosed accumulated surplus / (deficit)',unclosed),('Total equity and unclosed result',equity+unclosed),('Reconciliation difference',difference)]
    for label,value in values: rb.row({'label':label,'amount':value})
    return rb.build(notes=['Preliminary root-class statements, not a complete IPSAS financial statement set. No MDA/fund scope, detailed classification, notes, comparative columns or frozen historical snapshot. Cancelled postings are excluded using the native active ledger. Financial position includes prior-period balances and closing postings; performance excludes opening and Year End Close entries.']+(['A nonzero reconciliation difference is an exception; do not create balancing postings.'] if not performance else []))
