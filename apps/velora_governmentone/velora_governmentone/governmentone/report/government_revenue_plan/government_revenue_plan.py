from decimal import Decimal
import json
from velora import get_doc, throw
from velora.db import transaction
from velora.permissions import get_session
from velora.exceptions import PermissionDenied
from velora.reporting import Column, ReportBuilder
from velora_governmentone.ledger import submitted, lock_year


def execute(filters):
    if get_session().user != 'Administrator':
        raise PermissionDenied('Government Revenue Plan is Administrator-only during alpha.')
    year=filters['fiscal_year']; mda=filters.get('mda')
    get_doc('Financial Year',year)
    if mda: get_doc('MDA',mda)
    dims=['mda','fund','programme','account']
    months=[f'month_{i}' for i in range(1,13)]
    rb=ReportBuilder('Government Revenue Plan',[Column(k,k.title()) for k in dims]+[Column('annual','Annual estimate','Currency')]+[Column(k,f'Fiscal month {i}','Currency') for i,k in enumerate(months,1)],subtitle='Approved planning estimates only — actual revenue not integrated')
    totals={}
    with transaction():
        lock_year(year)
        for doc in submitted('Revenue Estimate',year):
            if mda and doc.mda!=mda: continue
            for row in doc.lines:
                key=(doc.mda,row.fund or '',row.programme or '',row.account)
                values=[Decimal(x) for x in json.loads(row.monthly_snapshot or '[]')]
                annual=Decimal(str(row.amount))
                if len(values)!=12 or sum(values)!=annual: throw('Approved revenue phasing snapshot is missing or inconsistent.')
                previous=totals.setdefault(key,[Decimal(0)]*12)
                totals[key]=[a+b for a,b in zip(previous,values)]
    for k,values in sorted(totals.items()):
        rb.row(dict(zip(dims,k))|dict(zip(months,values))|{'annual':sum(values)})
    if rb.rows: rb.total()
    return rb.build(notes=['Cancelled estimates excluded. Fiscal months are relative to financial year start. No actual revenue or GL amounts are inferred.'])
