from carematrix.operational_reports import execute as run

def execute(filters=None):
    return run('CareMatrix Invoice Activity','Patient Invoice','invoice_date','invoice_status','total_amount',filters)
