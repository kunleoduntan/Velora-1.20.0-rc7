from velora.reporting import Column, ReportBuilder
from velora_schoolone.fee_statements import outstanding_report_rows

def execute(filters):
    fields={'student':'Student','academic_term':'Academic Term','bill':'School Fee Bill','invoice':'Sales Invoice'}
    report=ReportBuilder('School Outstanding Fees',[Column('student','Student','Link'),Column('academic_term','Term','Link'),Column('bill','Fee Bill','Link'),Column('invoice','ERP Invoice','Link'),Column('currency','Currency'),Column('due_date','Due Date','Date'),Column('invoiced','Invoiced','Currency'),Column('settled','Settled','Currency'),Column('outstanding','Outstanding','Currency')])
    for row in outstanding_report_rows(filters['school'],filters.get('academic_term')):
        report.row(row,links={k:{'doctype':dt,'name':row[k]} for k,dt in fields.items()})
    return report.build()
