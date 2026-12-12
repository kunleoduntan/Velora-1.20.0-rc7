from carematrix.operational_reports import execute as run

def execute(filters=None):
    return run('CareMatrix Appointment Activity','Patient Appointment','appointment_date','status',None,filters)
