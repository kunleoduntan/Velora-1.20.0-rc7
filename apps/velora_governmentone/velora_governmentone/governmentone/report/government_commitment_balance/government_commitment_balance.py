"""Source-level budget reconciliation; never creates financial postings."""
from collections import defaultdict
from decimal import Decimal
from velora import get_doc, throw
from velora.db import transaction
from velora.permissions import get_session
from velora.exceptions import PermissionDenied
from velora.reporting import Column, ReportBuilder
from velora_governmentone.ledger import lock_year, position_map, submitted, key
from velora_governmentone.budget import amount
from velora_governmentone.erp_integration import activity


def execute(filters):
    if get_session().user != 'Administrator':
        raise PermissionDenied('Government Commitment Balance is Administrator-only during alpha.')
    year=filters['fiscal_year']; mda=filters.get('mda')
    get_doc('Financial Year',year)
    if mda: get_doc('MDA',mda)
    dimensions=[('commitment','Commitment'),('mda','MDA'),('fund','Fund'),('programme','Programme'),('account','Account')]
    measures=[('original','Original commitment'),('released','Released'),('obligated','Converted to obligation'),('paid','Paid expenditure'),('outstanding','Outstanding commitment')]
    rb=ReportBuilder('Government Commitment Balance',[Column(k,l) for k,l in dimensions]+[Column(k,l,'Currency') for k,l in measures],subtitle='Active budget sources only — not supplier liabilities or GL balances')
    with transaction():
        lock_year(year)
        positions=position_map(year)
        released=defaultdict(Decimal); obligated=defaultdict(Decimal)
        for doc in submitted('Commitment Release',year): released[doc.commitment]+=amount(doc.amount)
        for doc in submitted('Budget Obligation',year): obligated[doc.commitment]+=amount(doc.amount)
        commitments={c.name:c for c in submitted('Commitment',year)}
        paid=defaultdict(Decimal)
        for name,(gross,settled) in activity(year,commitments).items():
            obligated[name]+=gross; paid[name]+=settled
        check=defaultdict(lambda: [Decimal(0),Decimal(0)])
        for c in sorted(submitted('Commitment',year),key=lambda doc:doc.name):
            if mda and c.mda!=mda: continue
            original=amount(c.amount); outstanding=original-released[c.name]-obligated[c.name]
            if outstanding<0: throw('Commitment source reconciliation failed.')
            k=key(c.mda,c); check[k][0]+=outstanding; check[k][1]+=obligated[c.name]-paid[c.name]
            rb.row(dict(zip(('commitment','mda','fund','programme','account'),(c.name,*k)))|dict(original=original,released=released[c.name],obligated=obligated[c.name],paid=paid[c.name],outstanding=outstanding))
        for k,p in positions.items():
            if mda and k[0]!=mda: continue
            if check[k]!=[p.committed,p.obligated]: throw('Commitment totals do not reconcile to budget position.')
    if rb.rows: rb.total()
    return rb.build(notes=['Cancelled sources excluded. Explicitly linked base-currency service invoices and direct payments reconcile to native GL. Unlinked obligations are budget-only.'])
