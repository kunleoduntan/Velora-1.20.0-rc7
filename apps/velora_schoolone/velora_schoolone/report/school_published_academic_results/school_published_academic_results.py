from velora import get_doc, throw
from velora.reporting import Column, ReportBuilder
from velora_schoolone.report.school_enrollment_integrity.school_enrollment_integrity import pages

def execute(filters):
    school=get_doc('School',filters['school']).name
    f={'school':school,'docstatus':1}
    if filters.get('academic_term'):
        term=get_doc('Academic Term',filters['academic_term'])
        if term.school!=school:throw('Term must belong to selected school.')
        f['academic_term']=term.name
    report=ReportBuilder('School Published Academic Results',[Column('student','Student','Link'),Column('term','Term','Link'),Column('class','Class','Link'),Column('card','Report Card','Link'),Column('subject','Subject','Link'),Column('score','Score (%)','Float'),Column('grade','Grade')])
    for row in pages('Report Card',f,['name']):
        card=get_doc('Report Card',row['name'])
        if card.status!='Published':continue
        student=get_doc('Student',card.student);enrollment=get_doc('Student Enrollment',card.enrollment);term=get_doc('Academic Term',card.academic_term)
        if not (student.school==enrollment.school==term.school==school) or enrollment.student!=student.name:throw('Cross-school academic reference; review source records.')
        for subject in card.subjects or []:
            if get_doc('Subject',subject.subject).school!=school:throw('Cross-school subject reference.')
            values={'student':student.name,'term':term.name,'class':card.get('class'),'card':card.name,'subject':subject.subject,'score':subject.score,'grade':subject.grade}
            report.row(values,links={k:{'doctype':dt,'name':values[k]} for k,dt in {'student':'Student','term':'Academic Term','class':'Class','card':'Report Card','subject':'Subject'}.items() if values[k]})
    return report.build()
