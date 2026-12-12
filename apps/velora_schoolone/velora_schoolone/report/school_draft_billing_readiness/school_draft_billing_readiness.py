from velora.reporting import Column, ReportBuilder
from velora_schoolone.billing_automation import evaluate

def execute(filters):
    fields={'student':'Student','student_fee_structure':'Student Fee Structure','academic_term':'Academic Term','bill':'School Fee Bill'}
    report=ReportBuilder('School Draft Billing Readiness', [Column('student','Student','Link'),Column('student_fee_structure','Fee Structure','Link'),Column('academic_term','Term','Link'),Column('status','Readiness'),Column('bill','Draft Bill','Link')])
    for row in evaluate(filters['school'],filters.get('as_of')):
        report.row(row,links={k:{'doctype':dt,'name':row[k]} for k,dt in fields.items() if row.get(k)})
    return report.build()
