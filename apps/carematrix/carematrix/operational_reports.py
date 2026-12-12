"""Operational aggregates from caller-visible source rows only. Never a GL or historical balance report."""
from collections import defaultdict
from decimal import Decimal
from velora.reporting import Column, ReportBuilder
from . import host

def execute(title, dt, date_field, group, value, filters=None):
    filters=filters or {}
    host.has_permission(dt,'read',throw=True)
    a,b=filters.get('from_date'),filters.get('to_date')
    if a and b and host.getdate(a)>host.getdate(b): host.throw('From date must not exceed To date.')
    f={}
    if a or b: f[date_field]=host.date_range(a,b)
    meta=host.registry.get(dt)
    if getattr(meta,'is_submittable',False): f['docstatus']=1
    else: f['docstatus']=['!=',2]
    financial=dt=='CareMatrix Financial Event'
    has_currency=financial or dt=='Patient Invoice'
    stock=dt=='CareMatrix Stock Issue'
    fields=[group]+([value] if value else [])+(['cash_amount'] if financial else [])+(['currency'] if has_currency else [])+(['medication'] if stock else [])
    rows=host.get_list(dt,filters=f,fields=fields,limit_page_length=0)
    groups=defaultdict(lambda: [0,Decimal(0),Decimal(0)])
    for r in rows:
        # Field-restricted rows must not silently contribute incomplete financial totals.
        if any(k not in r for k in fields): host.throw('Required report fields are not readable.')
        key=(str(r.get(group) or 'Unspecified'),str(r.get('currency') or '') if has_currency else str(r.get('medication') or '') if stock else '')
        g=groups[key];g[0]+=1
        if value:g[1]+=Decimal(str(r.get(value) or 0))
        if financial:g[2]+=Decimal(str(r.get('cash_amount') or 0))
    cols=[Column('group',group.replace('_',' ').title()),Column('count','Records','Int')]
    if has_currency:cols.append(Column('currency','Currency'))
    if stock:cols.append(Column('medication','Medication'))
    if value:cols.append(Column('amount','Quantity' if value=='quantity' else 'Recorded amount','Float' if value=='quantity' else 'Currency'))
    if financial:cols.append(Column('cash','Cash magnitude (refunds shown separately)','Currency'))
    rb=ReportBuilder(title,cols)
    for (key,cur),g in sorted(groups.items()):
        row={'group':key,'count':g[0]}
        if value:row['amount']=float(g[1])
        if has_currency:row['currency']=cur
        if stock:row['medication']=cur
        if financial:row['cash']=float(g[2])
        rb.row(row)
    # Do not total unlike quantities/currencies or invoice and receipt magnitudes.
    return rb.build(filters=[('From',str(a or 'All')),('To',str(b or 'All')),('Basis','Current visible records; not historical balances')])
