"""Conservative opt-in draft generation using the native scheduler and document controller."""
from datetime import date, datetime
from zoneinfo import ZoneInfo
from sqlalchemy import update
from velora import db, get_doc, get_list, new_doc, throw
from velora.db.tables import get_table
from velora.permissions import get_session, ADMINISTRATOR, session_as


def rows(dt, filters):
    offset=0
    while True:
        batch=get_list(dt, filters=filters, fields=['name'],order_by='name asc',limit=250,offset=offset)
        yield from batch
        if len(batch)<250:return
        offset+=len(batch)


def evaluate(school_name, as_of=None, *, create=False):
    """Readiness projection or atomic draft generation for a single school.
    The scheduler uses the school-local date. Test/preview callers may supply an as-of date.
    """
    if create and get_session().user!='Administrator':throw('Scheduled billing execution is restricted to the system scheduler.')
    with db.transaction():
        if create:
            table=get_table('School')
            db.conn().execute(update(table).where(table.c.name==school_name).values(abbr=table.c.abbr))
        school=get_doc('School',school_name)
        settings=list(rows('School Settings',{'school':school_name}))
        if not settings or school.disabled:return []
        setting=get_doc('School Settings',settings[0]['name'])
        if not setting.current_term or not setting.default_academic_session:return []
        day=as_of or datetime.now(ZoneInfo(school.time_zone)).date()
        term=get_doc('Academic Term',setting.current_term)
        if term.school!=school_name or term.academic_session!=setting.default_academic_session:throw('Invalid current term.')
        schedules=list(rows('Fee Billing Schedule',{'school':school_name,'academic_session':term.academic_session}))
        if len(schedules)!=1:return []
        schedule=get_doc('Fee Billing Schedule',schedules[0]['name'])
        due=next((r.billing_date for r in schedule.entries if r.academic_term==term.name),None)
        if not due or day<due or day>term.end_date:return []
        result=[]
        for row in rows('Student Fee Structure',{'school':school_name}):
            sf=get_doc('Student Fee Structure',row['name']);e=get_doc('Student Enrollment',sf.enrollment)
            if e.academic_session!=term.academic_session:continue
            student=get_doc('Student',e.student)
            item={'student_fee_structure':sf.name,'student':student.name,'academic_term':term.name,'status':'Ready','bill':None}
            existing=list(rows('School Fee Bill',[['school','=',school_name],['student_fee_structure','=',sf.name],['academic_term','=',term.name],['docstatus','in',[0,1,2]]]))
            if existing:
                bills=[get_doc('School Fee Bill',r['name']) for r in existing];bill=next((b for b in bills if b.docstatus!=2),bills[0]);item.update(status='Review: cancelled bill' if bill.docstatus==2 else 'Already billed',bill=bill.name)
            elif student.school!=school_name or e.school!=school_name or student.status!='Active':item['status']='Review: inactive or mismatched student'
            elif e.start_date>term.start_date or (e.end_date and e.end_date<term.end_date):item['status']='Review: partial-term enrollment'
            else:
                structure=get_doc('Fee Structure',sf.fee_structure)
                subs={r.service_category:r for r in sf.subscriptions or [] if r.is_opted_in}
                charges=[r for r in structure.items if r.term==term.name and (r.is_mandatory or r.fee_category in subs)]
                if not charges:item['status']='Review: no billable charges'
                elif any(not get_doc('Fee Category',r.fee_category).is_recurring for r in charges):item['status']='Review: one-off charge present'
                elif not setting.enable_recurring_draft_billing:item['status']='Ready: automation disabled'
                elif create:
                    bill=new_doc('School Fee Bill',student_fee_structure=sf.name,academic_term=term.name).insert()
                    item.update(status='Draft created',bill=bill.name)
            result.append(item)
        return result


def generate_daily():
    """Called by Velora daily scheduler; each school is isolated in its own transaction."""
    with session_as(ADMINISTRATOR):
        schools=list(rows('School Settings',{'enable_recurring_draft_billing':1}))
        failures=[]
        for row in schools:
            setting=get_doc('School Settings',row['name'])
            try:evaluate(setting.school,create=True)
            except Exception:failures.append(setting.school)
        if failures:throw('Draft billing rolled back for school(s): '+', '.join(failures)+'. Review settings and source records.')
generate_daily.manages_transactions=True
