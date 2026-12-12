from carematrix.operational_reports import execute as run

def execute(filters=None):
    return run('CareMatrix Emergency Activity','Emergency Visit','arrival_date','triage_category',None,filters)
