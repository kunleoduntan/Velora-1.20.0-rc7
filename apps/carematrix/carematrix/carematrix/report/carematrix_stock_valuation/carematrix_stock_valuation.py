from decimal import Decimal
from velora.reporting import Column, ReportBuilder
from carematrix import host, standalone_stock as stock
from carematrix.standalone import money, integrated, currency

def execute(filters=None):
    host.has_permission(stock.BATCH,'read',throw=True);host.has_permission(stock.ISSUE,'read',throw=True)
    rb=ReportBuilder('CareMatrix Stock Valuation',[Column('batch','Batch'),Column('medication','Medication'),Column('warehouse','Warehouse'),Column('expiry','Expiry','Date'),Column('state','Stock Status'),Column('quantity','Quantity','Float'),Column('unit_cost','Acquisition Unit Cost','Currency'),Column('currency','Currency'),Column('value','Acquisition Value','Currency')])
    if integrated():host.throw('Inventory is owned by VeloraERP. Open the native Stock Balance report.')
    f={'docstatus':1};warehouse=(filters or {}).get('warehouse')
    if warehouse:f['warehouse']=warehouse
    fields=['name','medication','warehouse','expiry_date','quarantined','received_quantity','unit_cost']
    cur=currency()
    for row in host.get_list(stock.BATCH,filters=f,fields=fields,limit_page_length=0):
        if any(k not in row for k in fields):host.throw('Required batch fields are not readable.')
        issue_f={'batch':row.name,'docstatus':1}
        issues=host.get_list(stock.ISSUE,filters=issue_f,fields=['quantity'],limit_page_length=0)
        if len(issues)!=host.db.count(stock.ISSUE,issue_f) or any('quantity' not in x for x in issues):host.throw('Cannot calculate complete valuation with restricted stock issues.')
        remaining=stock.qty(row.received_quantity)-sum((stock.qty(x.quantity) for x in issues),Decimal(0))
        if remaining<0:host.throw('Negative stock: reconcile batch '+row.name)
        if not remaining:continue
        state='Quarantined' if row.quarantined else 'Expired' if host.getdate(row.expiry_date)<host.getdate(host.nowdate()) else 'Available'
        rb.row(dict(batch=row.name,medication=row.medication,warehouse=row.warehouse,expiry=row.expiry_date,state=state,quantity=float(remaining),unit_cost=float(row.unit_cost),currency=cur,value=float(money(remaining*stock.qty(row.unit_cost)))))
    return rb.build(filters=[('Basis','Current batch acquisition cost only; no impairment or GL')])
