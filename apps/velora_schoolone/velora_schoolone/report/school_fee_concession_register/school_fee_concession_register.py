from velora import get_doc, throw
from velora.reporting import Column, ReportBuilder
from velora_schoolone.academics import num
from velora_schoolone.report.school_enrollment_integrity.school_enrollment_integrity import pages

def execute(filters):
    school=get_doc('School',filters['school']).name
    f={'school':school,'docstatus':1}
    if filters.get('academic_term'):
        term=get_doc('Academic Term',filters['academic_term'])
        if term.school!=school:throw('Term must belong to selected school.')
        f['academic_term']=term.name
    report=ReportBuilder('School Fee Concession Register',[Column('bill','Fee Bill','Link'),Column('student','Student','Link'),Column('term','Term','Link'),Column('currency','Currency'),Column('gross','Gross','Currency'),Column('concession','Concession','Currency'),Column('net','Net','Currency'),Column('finding','Concession status')])
    for row in pages('School Fee Bill',f,['name']):
        bill=get_doc('School Fee Bill',row['name'])
        if not bill.approved_concession:continue
        concession=get_doc('Fee Concession',bill.approved_concession)
        sf=get_doc('Student Fee Structure',bill.student_fee_structure);e=get_doc('Student Enrollment',sf.enrollment);student=get_doc('Student',e.student)
        if not (concession.school==sf.school==e.school==student.school==school):throw('Cross-school billing reference; review source records.')
        valid=concession.docstatus==1 and concession.school_fee_bill==bill.name and num(concession.requested_amount)==num(bill.concession_amount) and num(bill.total_amount)-num(bill.concession_amount)==num(bill.net_amount)
        finding=('Fully waived' if num(bill.net_amount)==0 else 'Approved concession') if valid else 'Review concession cancellation or mismatch'
        values=dict(bill=bill.name,student=student.name,term=bill.academic_term,currency=bill.currency,gross=num(bill.total_amount),concession=num(bill.concession_amount),net=num(bill.net_amount),finding=finding)
        report.row(values,links={k:{'doctype':dt,'name':values[k]} for k,dt in {'bill':'School Fee Bill','student':'Student','term':'Academic Term'}.items()})
    return report.build()
