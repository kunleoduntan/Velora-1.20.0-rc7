"""Report calculations on trusted, already-authorized normalized snapshots.
No database access, no native report registration, no historical reconstruction.
"""
from decimal import Decimal
from portfolio.rules import day, ValidationError
from commercial.rules import money, live
from investment.rules import arrears, performance

def selected(rows, estates, start, end):
    if isinstance(estates,str) or not estates: raise ValidationError('Explicit authorized estate scope required')
    start,end=day(start),day(end)
    if start>end: raise ValidationError('Invalid report period')
    seen=set(); out=[]
    for r in rows:
        if not live(r) or r.get('estate') not in estates: continue
        if not start<=day(r['date'])<=end: continue
        ref=r.get('reference')
        if not ref or ref in seen: raise ValidationError('Missing or duplicate source reference')
        seen.add(ref); out.append(r)
    return out

def status_summary(rows, estates, start, end):
    out={}
    for r in selected(rows,estates,start,end):
        status=r.get('status')
        if not status: raise ValidationError('Missing status')
        out[status]=out.get(status,0)+1
    return out

def collection_report(rows, estates, start, end, currency):
    out={}
    for r in selected(rows,estates,start,end):
        if r.get('currency')!=currency or r.get('verified') is not True: raise ValidationError('Unverified amount or currency mismatch')
        kind=r.get('kind')
        if kind not in ('rent','service_charge','utility','property_sale'): raise ValidationError('Unknown billing kind')
        billed,paid=money(r['billed']),money(r['paid'])
        if paid>billed: raise ValidationError('Overpayment requires allocation')
        k=(r['estate'],kind); a=out.setdefault(k,dict(billed=Decimal(0),collected=Decimal(0),outstanding=Decimal(0)))
        a['billed']+=billed; a['collected']+=paid; a['outstanding']+=billed-paid
    for a in out.values(): a['collection_percent']=a['collected']/a['billed']*100 if a['billed'] else None
    return out

def budget_report(rows, estates, start, end, currency):
    out={}
    for r in selected(rows,estates,start,end):
        if r.get('currency')!=currency or r.get('verified') is not True or not r.get('category'): raise ValidationError('Invalid budget source')
        a=out.setdefault((r['estate'],r['category']),dict(budget=Decimal(0),actual=Decimal(0)))
        a['budget']+=money(r['budget']); a['actual']+=money(r['actual'])
    for a in out.values(): a['variance']=a['budget']-a['actual']
    return out

def occupancy(rows, estates, start, end):
    records=selected(rows,estates,start,end); out={}
    for r in records:
        if r.get('status') not in ('Occupied','Vacant','Unavailable'): raise ValidationError('Unknown occupancy status')
        a=out.setdefault(r['estate'],dict(occupied=0,vacant=0,unavailable=0)); a[r['status'].lower()]+=1
    for a in out.values():
        n=a['occupied']+a['vacant']; a['occupancy_percent']=Decimal(a['occupied'])*100/n if n else None
    return out

def visible_columns(rows, columns, required=()):
    if len(set(columns))!=len(columns) or not set(required)<=set(columns): raise ValidationError('Invalid columns')
    return [c for c in columns if c in required or any(r.get(c) is not None and r.get(c)!='' for r in rows)]
