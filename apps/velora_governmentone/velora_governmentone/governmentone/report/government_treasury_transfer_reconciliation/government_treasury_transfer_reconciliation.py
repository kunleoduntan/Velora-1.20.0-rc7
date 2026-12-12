from decimal import Decimal
from velora import get_doc,throw
from velora.db import transaction
from velora.permissions import get_session
from velora.exceptions import PermissionDenied
from velora.reporting import Column,ReportBuilder
from velora_governmentone.ledger import lock_year,submitted
from velora_governmentone.revenue_treasury import transfer_legs,verify_leg
from velora_governmentone.erp_integration import dec


def execute(filters):
    if get_session().user!='Administrator': raise PermissionDenied('Government Treasury Transfer Reconciliation is Administrator-only during alpha.')
    year=filters['fiscal_year']; get_doc('Financial Year',year)
    rb=ReportBuilder('Government Treasury Transfer Reconciliation',[Column('transfer','Authorisation'),Column('reference','Transfer reference'),Column('from_account','Source bank'),Column('to_account','Destination bank'),Column('payment','Native Payment'),Column('receipt','Native Receipt'),Column('authorised','Authorised amount','Currency'),Column('paid','Actual bank outflow','Currency'),Column('received','Actual bank inflow','Currency'),Column('in_transit','Verified clearing balance','Currency'),Column('status','Status')])
    with transaction():
        lock_year(year)
        for a in submitted('Treasury Transfer',year):
            legs=transfer_legs(a)
            if any(len(v)>1 for v in legs.values()): throw('Duplicate government transfer legs.')
            p=legs['Payment'][0] if legs['Payment'] else None; r=legs['Receipt'][0] if legs['Receipt'] else None
            clearing=[]
            for d in (p,r):
                if d: clearing.append(verify_leg(a,d,posted=True)[2])
            if r and not p or len(set(clearing))>1: throw('Invalid government transfer pairing.')
            paid=dec(p.total_amount) if p else Decimal(0); received=dec(r.total_amount) if r else Decimal(0)
            links={'transfer':{'doctype':'Treasury Transfer','name':a.name}}
            if p: links['payment']={'doctype':'Payment','name':p.name}
            if r: links['receipt']={'doctype':'Receipt','name':r.name}
            rb.row(dict(transfer=a.name,reference=a.transfer_reference,from_account=a.from_account,to_account=a.to_account,payment=p.name if p else '',receipt=r.name if r else '',authorised=dec(a.amount),paid=paid,received=received,in_transit=paid-received,status='Matched' if p and r else 'Awaiting Receipt' if p else 'Authorised'),links=links)
    if rb.rows: rb.total()
    return rb.build(notes=['Clearing balances are derived from verified active native payment and receipt GL entries. Cancel matched pairs from Treasury Transfer.'])
