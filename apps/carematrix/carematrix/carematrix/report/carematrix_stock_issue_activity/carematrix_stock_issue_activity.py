from carematrix.operational_reports import execute as run

def execute(filters=None):
    from carematrix.standalone import integrated
    from carematrix import host
    if integrated():host.throw("Inventory is owned by VeloraERP. Open Stock Movement Summary or Stock Ledger.")
    return run('CareMatrix Stock Issue Activity','CareMatrix Stock Issue','issue_date','warehouse','quantity',filters)
