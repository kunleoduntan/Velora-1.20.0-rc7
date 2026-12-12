"""School fee invoice projection. ERP owns settlement, not SchoolOne.
Portal usage is restricted to already authorized parent relationships by self_service.
The report uses ordinary document permissions (no elevated access).
"""
from velora import db, get_doc, get_list
from velora.db.tables import get_table
from sqlalchemy import select, or_
from .erp_billing import erp_available
from .academics import num


def parent_invoice_rows(school, student):
    """Only posted, approved invoices for this exact student and institution.
    No party identity, other customer invoices, free-form notes or receipt details.
    Caller must already have verified the parent grant and current relationship.
    """
    if not erp_available():
        return []
    from velora_erp.finance.invoice_settlement import outstanding_of
    b=get_table('School Fee Bill');sf=get_table('Student Fee Structure');e=get_table('Student Enrollment');i=get_table('Sales Invoice')
    q=select(i.c.name,i.c.invoice_date,i.c.due_date,i.c.currency,i.c.grand_total,i.c.amount_settled,i.c.payment_status,b.c.name.label('bill')).select_from(i.join(b,i.c.source_document==b.c.name).join(sf,b.c.student_fee_structure==sf.c.name).join(e,sf.c.enrollment==e.c.name)).where(i.c.source_doctype=='School Fee Bill',i.c.docstatus==1,or_(i.c.approval_status.is_(None),i.c.approval_status=='Approved'),b.c.docstatus==1,b.c.school==school,sf.c.school==school,e.c.school==school,e.c.student==student,i.c.party==b.c.erp_customer,i.c.currency==b.c.currency).order_by(i.c.invoice_date.desc(),i.c.name.desc()).limit(50)
    result=[]
    with db.transaction() as conn:
        found=conn.execute(q).mappings().all()
    for row in found:
        r=dict(row);out=outstanding_of(r)
        if out<0:continue  # inconsistent settlement requires ERP review, not a fabricated balance
        result.append({'invoice':r['name'],'bill':r['bill'],'date':str(r['invoice_date']),'due_date':str(r['due_date']),'currency':r['currency'],'total':str(num(r['grand_total'])),'settled':str(num(r['amount_settled'] or 0)),'outstanding':str(out),'payment_status':r['payment_status']})
    return result


def outstanding_report_rows(school, term=None):
    """Permission-aware report using posted invoices only; no unrelated party balances."""
    if not erp_available():return
    from velora_erp.finance.invoice_settlement import outstanding_of
    from .billing_automation import rows
    filters={'school':school,'docstatus':1}
    if term:filters['academic_term']=term
    for row in rows('School Fee Bill',filters):
        b=get_doc('School Fee Bill',row['name'])
        sf=get_doc('Student Fee Structure',b.student_fee_structure);e=get_doc('Student Enrollment',sf.enrollment);student=get_doc('Student',e.student)
        if not (sf.school==e.school==student.school==school):continue
        for inv in get_list('Sales Invoice',filters={'source_doctype':'School Fee Bill','source_document':b.name,'docstatus':1},fields=['name','party','currency','approval_status','grand_total','amount_settled','due_date'],limit=20):
            if inv['party']!=b.erp_customer or inv['currency']!=b.currency or inv['approval_status'] not in (None,'Approved'):continue
            outstanding=outstanding_of(inv)
            if outstanding<=0:continue
            yield {'student':student.name,'academic_term':b.academic_term,'bill':b.name,'invoice':inv['name'],'currency':inv['currency'],'due_date':inv['due_date'],'invoiced':num(inv['grand_total']),'settled':num(inv['amount_settled'] or 0),'outstanding':outstanding}
