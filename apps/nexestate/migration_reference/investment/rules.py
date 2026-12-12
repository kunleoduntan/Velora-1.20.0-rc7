"""Pure rules; callers must authenticate and verify underlying records atomically."""
from decimal import Decimal, InvalidOperation
from portfolio.rules import day, amount, ValidationError
from commercial.rules import money, live

def signed(v):
    try: n=Decimal(str(v))
    except (InvalidOperation,ValueError,TypeError): raise ValidationError('Invalid amount')
    if not n.is_finite(): raise ValidationError('Nonfinite amount')
    return n

def performance(value, cost, income, expenses, capital_gain=0):
    value,cost,income,expenses=map(money,(value,cost,income,expenses))
    if not value or not cost: raise ValidationError('Positive valuation and investment cost required')
    noi=income-expenses
    return dict(noi=noi, yield_percent=noi/value*100, roi_percent=(noi+signed(capital_gain))/cost*100)

def portfolio_value(rows, as_of, currency):
    cutoff=day(as_of); latest={}
    for r in rows:
        if not live(r) or day(r['valuation_date'])>cutoff: continue
        p=r.get('property')
        if not p or not r.get('valuer') or not r.get('evidence') or r.get('currency')!=currency: raise ValidationError('Missing valuation evidence or currency mismatch')
        d=day(r['valuation_date']); v=money(r['valuation_amount'])
        if p in latest and latest[p][0]==d: raise ValidationError('Ambiguous valuation')
        if p not in latest or d>latest[p][0]: latest[p]=(d,v)
    return sum((v for d,v in latest.values()),Decimal(0))

def irr(flows):
    """Annual equally spaced flows, conventional single sign change only."""
    f=list(map(signed,flows))
    if len(f)<2 or f[0]>=0 or any(x<0 for x in f[1:]) or not any(x>0 for x in f[1:]): raise ValidationError('Conventional cash flow required')
    def npv(r): return sum(x/(1+r)**i for i,x in enumerate(f))
    lo,hi=Decimal('-.999999'),Decimal(1)
    while npv(hi)>0 and hi<1000000: hi*=2
    if npv(lo)<0 or npv(hi)>0: raise ValidationError('IRR outside supported range')
    for _ in range(100):
        mid=(lo+hi)/2
        if npv(mid)>0: lo=mid
        else: hi=mid
    return (lo+hi)/2*100

def legal_case(r):
    if not all(r.get(k) for k in ('case_title','estate','case_type','filed_date')): raise ValidationError('Incomplete case')
    day(r['filed_date'])
    if r.get('status') not in ('Open','In Court','Resolved','Dismissed'): raise ValidationError('Invalid case status')
    if r['status'] in ('Resolved','Dismissed') and not r.get('outcome_notes'): raise ValidationError('Outcome evidence required')
    return r

def notice(r):
    if not r.get('recipient_name') or not (r.get('legal_case') or r.get('debt_collection_case')): raise ValidationError('Recipient and case required')
    if r.get('status') not in ('Draft','Issued','Acknowledged'): raise ValidationError('Invalid notice status')
    if r['status']!='Draft':
        day(r['issued_date'])
        if not r.get('notice_document') or not r.get('delivery_method') or not r.get('authority_reference'): raise ValidationError('Notice evidence and authority required')
    return r

def policy(r, as_of):
    start,end=day(r['start_date']),day(r['expiry_date']); now=day(as_of)
    if start>end or not all(r.get(k) for k in ('policy_number','insurer','estate')) or money(r['coverage_amount'])<=0: raise ValidationError('Invalid policy')
    money(r['premium_amount'])
    if not live(r): return 'Cancelled'
    return 'Pending' if now<start else 'Expired' if now>end else 'Active'

def claim(r, p, prior_paid=0):
    if not live(p) or policy(p,r['claim_date'])!='Active' or not r.get('description') or not r.get('evidence'): raise ValidationError('Claim outside coverage or missing evidence')
    v=money(r['claim_amount']); paid=money(prior_paid)
    if not v or v+paid>money(p['coverage_amount']): raise ValidationError('Claim exceeds remaining coverage')
    return v

def arrears(rows, as_of, debtor):
    now=day(as_of); buckets={k:Decimal(0) for k in ('current','1-30','31-60','61-90','90+')}; seen=set()
    for r in rows:
        if not live(r): continue
        ref=r.get('reference')
        if not ref or ref in seen or r.get('debtor')!=debtor or not r.get('verified'): raise ValidationError('Invalid receivable source')
        seen.add(ref); bal=money(r['amount'])-money(r.get('paid',0))
        if bal<0: raise ValidationError('Excess receipt requires allocation')
        age=(now-day(r['due_date'])).days
        k='current' if age<=0 else '1-30' if age<=30 else '31-60' if age<=60 else '61-90' if age<=90 else '90+'
        buckets[k]+=bal
    return buckets

def restructure(balance, schedule, authority):
    if not authority or not schedule: raise ValidationError('Authority and schedule required')
    dates=[day(r['due_date']) for r in schedule]; amounts=[money(r['amount']) for r in schedule]
    if any(a<=0 for a in amounts) or any(a>=b for a,b in zip(dates,dates[1:])) or sum(amounts)!=money(balance): raise ValidationError('Invalid restructuring schedule')
    return list(zip(dates,amounts))
