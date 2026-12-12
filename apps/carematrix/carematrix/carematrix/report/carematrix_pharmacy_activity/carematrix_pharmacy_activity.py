from carematrix.operational_reports import execute as run

def execute(filters=None):
    return run('CareMatrix Pharmacy Activity','Pharmacy Dispensing','dispensing_date','dispensing_status','total_amount',filters)
