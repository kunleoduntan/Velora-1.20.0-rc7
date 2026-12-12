from carematrix.operational_reports import execute as run

def execute(filters=None):
    return run('CareMatrix Financial Event Reconciliation','CareMatrix Financial Event','posting_date','event_type','amount',filters)
