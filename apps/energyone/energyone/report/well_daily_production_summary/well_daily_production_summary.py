from energyone.services.production_reporting import production_report

def execute(filters):
    return production_report(filters, 'Well Daily Production Summary', True)
