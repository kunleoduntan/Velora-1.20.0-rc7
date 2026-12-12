from carematrix.operational_reports import execute as run

def execute(filters=None):
    return run('CareMatrix Remittance Activity','HMO Remittance','remittance_date','hmo','amount_received',filters)
