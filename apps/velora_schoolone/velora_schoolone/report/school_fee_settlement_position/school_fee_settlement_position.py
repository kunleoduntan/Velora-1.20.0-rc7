from collections import defaultdict
from decimal import Decimal
from velora import get_doc, throw, registry
from velora.permissions import check_permission
from velora.reporting import Column, ReportBuilder
from velora_schoolone.erp_billing import erp_available
from velora_schoolone.academics import num
from velora_schoolone.report.school_enrollment_integrity.school_enrollment_integrity import pages
from velora_schoolone.visual_scope import academic_scope, class_in_scope


def execute(filters):
    school,term=academic_scope(filters)
    rb=ReportBuilder('School Fee Settlement Position',[Column('academic_term','Academic Term','Link'),Column('currency','Currency'),Column('invoice_count','Posted invoices','Int'),Column('invoiced','Invoiced','Currency',total='none'),Column('settled','Settled','Currency',total='none'),Column('outstanding','Outstanding','Currency',total='none')])
    notes=['Current posted and approved school-linked ERP invoices only, including fully settled invoices. Settled includes all native invoice allocations, not cash alone. Not a revenue, historical as-of or bank reconciliation report. Totals are kept separate by currency.']
    if not erp_available():return rb.build(notes=notes+['VeloraERP is not installed; financial settlement position unavailable.'])
    from velora_erp.finance.invoice_settlement import outstanding_of
    check_permission(registry.get('Sales Invoice'),'read')
    f={'school':school,'docstatus':1}
    if term:f['academic_term']=term
    groups=defaultdict(lambda:[0,Decimal(0),Decimal(0),Decimal(0)])
    for item in pages('School Fee Bill',f,['name']):
        b=get_doc('School Fee Bill',item['name']);sf=get_doc('Student Fee Structure',b.student_fee_structure);e=get_doc('Student Enrollment',sf.enrollment);st=get_doc('Student',e.student);t=get_doc('Academic Term',b.academic_term)
        if not sf.school==e.school==st.school==t.school==school or t.academic_session!=e.academic_session:throw('Cross-school or session fee reference.')
        if not class_in_scope(e.school_class,school,filters):continue
        invoices=list(pages('Sales Invoice',{'source_doctype':'School Fee Bill','source_document':b.name,'docstatus':1},['name','party','currency','approval_status','grand_total','amount_settled']))
        if len(invoices)>1:throw('Multiple posted invoices for school fee bill; reconcile in ERP.')
        for inv in invoices:
            if inv['approval_status'] not in (None,'Approved'):continue
            if inv['party']!=b.erp_customer or inv['currency']!=b.currency:throw('Fee invoice customer or currency mismatch; reconcile in ERP.')
            amount=num(inv['grand_total']);settled=num(inv['amount_settled'] or 0);out=outstanding_of(inv)
            if amount<0 or settled<0 or out<0 or amount-settled!=out or amount!=num(b.net_amount):throw('Invalid native invoice settlement; reconcile in ERP.')
            group=groups[(b.academic_term,inv['currency'])];group[0]+=1;group[1]+=amount;group[2]+=settled;group[3]+=out
    for (t,c),values in sorted(groups.items()):
        rb.row(dict(academic_term=t,currency=c,invoice_count=values[0],invoiced=values[1],settled=values[2],outstanding=values[3]),links={'academic_term':{'doctype':'Academic Term','name':t}})
    currencies={c for _,c in groups}
    summary=[]
    if len(currencies)==1:
        rb.currency=next(iter(currencies))
        for index,label in [(0,'Posted invoices'),(1,'Invoiced'),(2,'Settled'),(3,'Outstanding')]:
            summary.append({'label':label,'value':sum(v[index] for v in groups.values()),'fieldtype':'Int' if index==0 else 'Currency'})
    return rb.build(summary=summary,notes=notes)
