from carematrix.operational_reports import execute as run

def execute(filters=None):
    return run('CareMatrix Admission Activity','Patient Admission','admission_date','admission_status',None,filters)
