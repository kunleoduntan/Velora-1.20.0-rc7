"""Read-only enrollment reconciliation; never mutate historical or master records."""
from datetime import date
from velora import get_doc, get_list, throw
from velora.reporting import Column, ReportBuilder


def pages(doctype, filters, fields):
    offset = 0
    while True:
        rows = get_list(doctype, filters=filters, fields=fields, order_by='name asc', limit=500, offset=offset)
        yield from rows
        if len(rows) < 500:
            return
        offset += len(rows)


def execute(filters):
    school = get_doc('School', filters['school'])
    try:
        day = date.fromisoformat(str(filters['as_of']))
    except (ValueError, KeyError, TypeError):
        throw('Provide a valid as-of date.')
    campus = filters.get('campus')
    if campus and get_doc('Campus', campus).school != school.name:
        throw('Campus must belong to selected school.')
    fields = ['name','student','school_class','class_section','academic_session','start_date','end_date']
    by_student = {}
    for row in pages('Student Enrollment', {'school':school.name}, fields):
        session = get_doc('Academic Session', row['academic_session'])
        if session.school != school.name:
            throw('Enrollment session belongs to another school; review source records.')
        row['session_start'] = session.start_date
        row['effective_end'] = row['end_date'] or session.end_date
        by_student.setdefault(row['student'], []).append(row)
    columns = [Column('student','Student','Link'),Column('status','Current master status'),Column('effective_class','Class on selected date','Link'),Column('effective_section','Section on selected date','Link'),Column('latest_class','Latest registered class','Link'),Column('master_class','Student master class','Link'),Column('finding','Master reconciliation')]
    report = ReportBuilder('School Enrollment Integrity', columns)
    sf = {'school':school.name}
    if campus: sf['campus'] = campus
    for student in pages('Student', sf, ['name','status','current_class','current_section','current_academic_session']):
        records = by_student.get(student['name'], [])
        latest = max(records, key=lambda r:(r['session_start'],r['name']), default=None)
        effective = [r for r in records if r['start_date'] <= day <= r['effective_end']]
        actual = (student['current_class'] or None,student['current_section'] or None,student['current_academic_session'] or None)
        expected = (latest['school_class'],latest['class_section'] or None,latest['academic_session']) if latest else (None,None,None)
        finding = 'No enrollment records' if not latest else ('Matches latest registration' if actual==expected else 'Master mismatch — review')
        if len(effective)>1: finding = 'Overlapping enrollment — review'
        active = effective[0] if len(effective)==1 else None
        row = {'student':student['name'],'status':student['status'],'effective_class':active['school_class'] if active else None,'effective_section':active['class_section'] if active else None,'latest_class':latest['school_class'] if latest else None,'master_class':student['current_class'],'finding':finding}
        report.row(row,links={k:{'doctype':dt,'name':row[k]} for k,dt in {'student':'Student','effective_class':'Class','effective_section':'Class Section','latest_class':'Class','master_class':'Class'}.items() if row[k]})
    return report.build()
