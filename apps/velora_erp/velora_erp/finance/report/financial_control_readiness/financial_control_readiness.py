from datetime import date
from sqlalchemy import select, func
from velora import db
from velora.db.tables import get_table
from velora.reporting import Column, ReportBuilder
from velora_erp.finance.reconciliation_history import require_admin, SNAPSHOT, CASE


def execute(filters=None):
    require_admin()
    s=get_table(SNAPSHOT); c=get_table(CASE)
    with db.transaction() as conn:
        snap=conn.execute(select(s.c.name,s.c.scan_date,s.c.exception_count,s.c.review_count,s.c.coverage_gap_count,s.c.row_count).order_by(s.c.captured_at.desc(),s.c.name.desc()).limit(1)).mappings().first()
        counts=dict(conn.execute(select(c.c.status,func.count()).group_by(c.c.status)).all())
    rb=ReportBuilder('Financial Control Readiness',[Column('check','Control Check'),Column('count','Count','Int',total='none'),Column('result','Result'),Column('detail','Evidence / Required Action')])
    def add(check,count,ok,detail): rb.row(dict(check=check,count=count,result='Pass' if ok else 'Review required',detail=detail))
    fresh=bool(snap and snap['scan_date']==date.today())
    add('Current reconciliation evidence',None,fresh,str(snap['name']) if snap else 'No snapshot exists. Run reconciliation now or enable the daily scan.')
    add('Nonempty comparison population',snap['row_count'] if snap else None,bool(snap and snap['row_count']>0),'A missing or empty observation population cannot establish readiness.')
    for field,label in [('exception_count','Observed exceptions'),('review_count','Observed review rows'),('coverage_gap_count','Incomplete or unsupported comparisons')]:
        count=snap[field] if snap else None
        add(label,count,bool(fresh and count==0),'Resolve discrepancies or complete the comparison evidence.')
    for status in ('Open','Not Observed'):
        count=counts.get(status,0)
        add('Persistent cases: '+status,count,count==0,'Disappearing observations are not resolved automatically.')
    return rb.build(notes=['Advisory current-state financial control screening only. Not formal period-close approval, historical reconciliation, or a substitute for the existing financial close workflow.'])
