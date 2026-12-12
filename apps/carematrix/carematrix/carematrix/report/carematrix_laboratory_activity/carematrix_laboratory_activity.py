from carematrix.operational_reports import execute as run

def execute(filters=None):
    return run('CareMatrix Laboratory Activity','Lab Test Result','result_date','result_status',None,filters)
