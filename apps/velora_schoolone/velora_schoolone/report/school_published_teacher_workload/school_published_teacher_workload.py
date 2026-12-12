import json
from collections import defaultdict
from velora import get_doc, throw
from velora.reporting import Column, ReportBuilder
from velora_schoolone.report.school_enrollment_integrity.school_enrollment_integrity import pages
from velora_schoolone.visual_scope import academic_scope, class_in_scope


def execute(filters):
    school, term = academic_scope(filters)
    f={'school':school,'docstatus':1}
    if term:f['academic_term']=term
    groups=defaultdict(int)
    for h in pages('Class Timetable',f,['name']):
        tt=get_doc('Class Timetable',h['name'])
        if tt.status!='Published':throw('Submitted timetable publication status is inconsistent.')
        sec=get_doc('Class Section',tt.class_section)
        t=get_doc('Academic Term',tt.academic_term)
        if t.school!=school or sec.school!=school:throw('Cross-school timetable reference.')
        if not class_in_scope(sec.school_class,school,filters):continue
        try: entries=json.loads(tt.published_schedule or '[]')
        except (TypeError,ValueError):throw('Invalid published timetable snapshot.')
        if not entries:throw('Published timetable snapshot is missing.')
        for row in entries:
            teacher=get_doc('Teacher',row['teacher'])
            entry=get_doc('Class Timetable Entry',row['entry'])
            if teacher.school!=school or entry.school!=school or entry.class_timetable!=tt.name or row['class_id']!=sec.school_class or row['term_id']!=tt.academic_term or entry.teacher!=teacher.name:throw('Inconsistent published timetable reference.')
            groups[(tt.academic_term,teacher.name)]+=1
    rb=ReportBuilder('School Published Teacher Workload',[Column('academic_term','Academic Term','Link'),Column('teacher','Teacher','Link'),Column('scheduled_slots','Published teaching slots','Int')])
    for (term,teacher), count in sorted(groups.items()):
        rb.row(dict(academic_term=term,teacher=teacher,scheduled_slots=count),links={'academic_term':{'doctype':'Academic Term','name':term},'teacher':{'doctype':'Teacher','name':teacher}})
    return rb.build(summary=[{'label':'Published teaching slots','value':sum(groups.values()),'fieldtype':'Int'}],notes=['Published weekly timetable slots, not actual time worked, attendance, teacher performance or salary calculations.'])
