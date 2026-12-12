"""Budget-only source ledger. Submitted documents are the persistent journal.
No GL posting or independent editable balances. Administrator-only alpha.
"""
from decimal import Decimal
from sqlalchemy import select
from velora import get_doc, throw
from velora.db import conn
from velora.db.tables import get_table
from .budget_position import Position
from .budget import amount


def lock_year(year):
    t=get_table('Financial Year')
    if not conn().execute(select(t.c.name).where(t.c.name==year).with_for_update()).first():
        throw('Financial year unavailable.')


def submitted(kind,year,exclude=None):
    t=get_table(kind)
    q=select(t.c.name).where(t.c.fiscal_year==year,t.c.docstatus==1)
    if exclude: q=q.where(t.c.name!=exclude)
    return [get_doc(kind,n,ignore_permissions=True) for n in conn().execute(q).scalars()]


def key(mda,row):
    return (mda,row.fund or '',row.programme or '',row.account)


def position_map(year, candidate=None, exclude=None):
    """Internal calculation, not a public report API. Caller holds year lock.
    Rebuild active balances from authoritative sources, never from drafts.
    """
    types=('Appropriation','Budget Revision','Budget Release','Commitment','Commitment Release','Budget Obligation')
    docs={dt:submitted(dt,year,exclude[1] if exclude and exclude[0]==dt else None) for dt in types}
    if candidate: docs[candidate.doctype].append(candidate)
    p={}; used=set(); original=set()
    def apply(k,action,v):
        try: p[k]=p.get(k,Position()).apply(action,v)
        except ValueError as e: throw(f'Budget {k}: {e}')
    # Original first, then supplementary, with duplicate source protection.
    for a in sorted(docs['Appropriation'],key=lambda d:(d.appropriation_type!='Original',str(d.approval_date),d.name)):
        for row in a.budgets:
            b=get_doc('MDA Budget',row.mda_budget,ignore_permissions=True)
            if b.docstatus!=1 or b.fiscal_year!=year or b.budget_type!=a.appropriation_type: throw('Submitted matching budget required.')
            if b.name in used: throw('Budget already appropriated.')
            if b.budget_type=='Supplementary' and b.mda not in original: throw('Original appropriation required first.')
            if b.budget_type=='Original': original.add(b.mda)
            used.add(b.name)
            for line in b.lines: apply(key(b.mda,line),'appropriate',amount(line.amount))
    # Replay all active events by date. Later releases cannot retroactively
    # authorise an earlier commitment or payment; same-day release precedes spend.
    commitments={d.name:d for d in docs['Commitment']}
    remaining={}
    evidence=set()
    events=[]
    for dt,field,kind in [('Budget Revision','posting_date',0),('Budget Release','release_date',1),('Commitment','commitment_date',2),('Commitment Release','release_date',3),('Budget Obligation','obligation_date',4)]:
        for d in docs[dt]: events.append((str(getattr(d,field)),kind,d.name,d,None))
    from .erp_integration import activity
    activity(year,commitments,events=events)
    for date,kind,name,d,v in sorted(events,key=lambda x:(x[0],x[1],x[2])):
        if kind in (0,1):
            for line in d.lines:
                k=key(line.mda,line)
                if kind==0:
                    change=Decimal(str(line.amount_change))
                    apply(k,'appropriate' if change>0 else 'reduce',abs(change))
                else: apply(k,'release_authority' if d.release_channel=='Spending Authority' else 'release_cash',amount(line.amount))
        elif kind==2:
            remaining[d.name]=amount(d.amount)
            apply(key(d.mda,d),'commit',remaining[d.name])
        elif kind in (3,4,5):
            c=commitments.get(d.commitment) if kind!=5 else d
            value=amount(d.amount) if kind!=5 else v
            if c is None or value>remaining.get(c.name,Decimal(0)):
                throw('Release or obligation exceeds or lacks its active source commitment.')
            remaining[c.name]-=value
            if kind==4:
                ref=(c.name,d.evidence_reference.strip().casefold())
                if ref in evidence: throw('Duplicate obligation evidence for commitment.')
                evidence.add(ref)
            apply(key(c.mda,c),'obligate' if kind in (4,5) else 'release_commitment',value)
        elif kind==6:
            apply(key(d.mda,d),'pay',v)
    # Genuine agent deductions are already incurred/paid out of gross revenue.
    # They are recorded even where unbudgeted; never reject actual collection
    # merely to hide a budget breach. Future commitments check the deficit.
    from .revenue_treasury import revenue_activity
    for b,receipt,income,deductions in revenue_activity(year):
        for account,value in deductions.items():
            apply((b.mda,b.fund or '',b.programme or '',account),'deduct_remittance',value)
    if candidate and candidate.doctype=='Commitment' and p[key(candidate.mda,candidate)].available<0:
        throw('Insufficient authority after verified revenue remittance deductions.')
    return p
