from velora import get_doc
from velora.db import transaction
from velora.permissions import get_session
from velora.exceptions import PermissionDenied
from velora.reporting import Column, ReportBuilder
from velora_governmentone.ledger import lock_year, position_map


def execute(filters):
    # Source replay deliberately bypasses per-document permissions; only the
    # built-in Administrator may use this alpha report until row scoping exists.
    if get_session().user != 'Administrator':
        raise PermissionDenied('Government Budget Position is Administrator-only during alpha.')
    year=filters['fiscal_year']; mda=filters.get('mda')
    get_doc('Financial Year',year)
    if mda: get_doc('MDA',mda)
    measures=[('appropriation','Final appropriation'),('authority','Spending authority'),('cash','Cash allocation'),('committed','Outstanding commitment'),('obligated','Outstanding obligation'),('paid','Direct supplier payments'),('remittance_deductions','Agent deductions already paid'),('consumed','Budget consumed'),('available','Available authority')]
    rb=ReportBuilder('Government Budget Position',[Column(k,l) for k,l in [('mda','MDA'),('fund','Fund'),('programme','Programme'),('account','Account')]]+[Column(k,l,'Currency') for k,l in measures],subtitle='Current active documents — not historical as-of or GL balances')
    with transaction():
        lock_year(year)
        for k,p in sorted(position_map(year).items()):
            if mda and k[0]!=mda: continue
            rb.row(dict(zip(('mda','fund','programme','account'),k))|{n:getattr(p,n) for n,_ in measures})
    if rb.rows: rb.total()
    return rb.build(notes=['Linked base-currency service invoices and direct supplier payments are reconciled to native GL. Actual agent deductions consume budget even if unbudgeted; negative availability is an exception. Unlinked budget obligations are budget-only. Cash allocation is not a bank balance. Cancelled documents are excluded.'])
