from carematrix.operational_reports import execute as run

def execute(filters=None):
    return run('CareMatrix Theatre Activity','Surgery','surgery_date','surgery_status',None,filters)
