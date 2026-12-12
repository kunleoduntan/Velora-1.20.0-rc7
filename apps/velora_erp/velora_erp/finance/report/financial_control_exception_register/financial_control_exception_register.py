from sqlalchemy import select
from velora import db, throw
from velora.db.tables import get_table
from velora.reporting import Column, ReportBuilder
from velora_erp.finance.reconciliation_history import require_admin, CASE, LIMIT


def execute(filters=None):
    require_admin()
    status=(filters or {}).get('status') or 'All'
    if status not in ('All','Open','Not Observed','Reconciled'): throw('Invalid case status.')
    fields=('name','scope','account','basis','source_document','status','last_result','first_seen','last_seen','last_checked','resolved_on','latest_snapshot','investigation_owner','investigation_state','investigation_notes')
    t=get_table(CASE)
    q=select(*(t.c[f] for f in fields)).order_by(t.c.status,t.c.scope,t.c.account,t.c.name).limit(LIMIT+1)
    if status!='All': q=q.where(t.c.status==status)
    with db.transaction() as conn: rows=conn.execute(q).mappings().all()
    if len(rows)>LIMIT: throw('Register exceeds the safety limit.')
    rb=ReportBuilder('Financial Control Exception Register',[Column('name','Exception'),Column('scope','Control Area'),Column('account','Account'),Column('basis','Comparison Basis'),Column('source_document','Source Document / Party'),Column('status','Case Status'),Column('last_result','Last Observed Result'),Column('first_seen','First Seen','Date'),Column('last_seen','Last Seen','Date'),Column('last_checked','Last Checked','Date'),Column('resolved_on','Reconciled On','Date'),Column('latest_snapshot','Latest Evidence'),Column('investigation_owner','Investigation Owner'),Column('investigation_state','Investigation State'),Column('investigation_notes','Investigation Notes')])
    for row in rows: rb.row(dict(row))
    return rb.build(filters=[('Case Status',status)],notes=['Not Observed is unresolved; no automatic closure based on missing evidence. Reconciled denotes a subsequent explicit matched observation, not a formal period-close approval.'])
