"""Framework-independent rules. Native adapters must verify sources, scope and lock records."""
from decimal import Decimal, ROUND_DOWN
from commercial.rules import money, live, percent
from portfolio.rules import amount, day, ValidationError

def allocate(total, units, method):
    total=money(total); weights={}
    for u in units:
        if not live(u): continue
        k=u.get('property')
        if not k or k in weights: raise ValidationError('Missing or duplicate property')
        field={'Area-based':'area','Consumption-based':'consumption','Weighted':'weight'}.get(method)
        if method!='Equal Allocation' and field is None: raise ValidationError('Unknown allocation method')
        weights[k]=Decimal(1) if field is None else amount(u[field])
    denominator=sum(weights.values(),Decimal(0))
    if denominator<=0: raise ValidationError('Positive allocation basis required')
    raw={k:total*v/denominator for k,v in weights.items()}
    result={k:v.quantize(Decimal('.01'),rounding=ROUND_DOWN) for k,v in raw.items()}
    cents=int((total-sum(result.values()))*100)
    for k in sorted(raw,key=lambda k:(-(raw[k]-result[k]),k))[:cents]: result[k]+=Decimal('.01')
    return result

def budget_total(items):
    seen=set(); total=Decimal(0)
    for r in items:
        k=r.get('category')
        if not k or k in seen: raise ValidationError('Missing or repeated category')
        seen.add(k); total+=money(r['budgeted_amount'])
    return total

def charge_invoice(row, existing, verified_paid=0):
    start,end=day(row['billing_period_from']),day(row['billing_period_to'])
    if start>end or day(row['due_date'])<start or not all(row.get(k) for k in ('property','estate','service_charge_budget')): raise ValidationError('Invalid billing scope or dates')
    for old in existing:
        if live(old) and all(old.get(k)==row[k] for k in ('property','estate','service_charge_budget')) and max(start,day(old['billing_period_from']))<=min(end,day(old['billing_period_to'])): raise ValidationError('Overlapping service charge invoice')
    total=money(row['amount'])+money(row.get('penalty_amount',0)); paid=money(verified_paid)
    if paid>total: raise ValidationError('Allocate excess separately')
    return {'total_amount':total,'outstanding_amount':total-paid}

def reading(meter, previous, current, reading_date, source, evidence):
    if meter.get('status')!='Active' or not meter.get('meter_number') or not evidence or source not in ('Manual','IoT/Smart Meter','Estimated'): raise ValidationError('Active meter and evidence required')
    date=day(reading_date)
    if meter.get('last_reading_date') and date<=day(meter['last_reading_date']): raise ValidationError('Non-increasing reading date')
    p,c=amount(previous),amount(current)
    if meter.get('last_reading') is not None and p!=amount(meter['last_reading']): raise ValidationError('Previous reading mismatch')
    if c<p: raise ValidationError('Meter reset requires separate verified procedure')
    return c-p

def tariff_charge(consumption, tariff):
    q=amount(consumption); model=tariff.get('billing_model')
    if model=='Flat Rate': charge=q*amount(tariff['flat_rate_per_unit'])
    elif model=='Tiered/Banded':
        charge=Decimal(0); cursor=Decimal(0); bands=tariff.get('bands',[])
        if not bands: raise ValidationError('Missing tariff bands')
        for i,b in enumerate(bands):
            lo=amount(b['band_from']); hi=None if b.get('band_to') is None else amount(b['band_to']); rate=amount(b['rate_per_unit'])
            if lo!=cursor or (hi is not None and hi<=lo) or (hi is None and i!=len(bands)-1): raise ValidationError('Invalid tariff bands')
            charge+=max(Decimal(0),min(q,hi if hi is not None else q)-lo)*rate
            if hi is None: cursor=max(q,lo)
            else: cursor=hi
        if q>cursor: raise ValidationError('Consumption outside tariff bands')
    else: raise ValidationError('Unknown tariff model')
    charge=money(charge); fixed=money(tariff.get('fixed_charge',0)); tax=money((charge+fixed)*percent(tariff.get('tax_percent',0))/100)
    return {'consumption_charge':charge,'fixed_charge':fixed,'tax_amount':tax,'total_amount':charge+fixed+tax}

def utility_bill(meter, reading_ref, consumption, tariff, existing):
    if not reading_ref or not meter.get('meter_number') or meter.get('status')!='Active' or not meter.get('utility_type') or meter.get('utility_type')!=tariff.get('utility_type'): raise ValidationError('Invalid meter or tariff scope')
    if any(live(x) and x.get('meter_reading')==reading_ref for x in existing): raise ValidationError('Reading already billed')
    return tariff_charge(consumption,tariff)

def reconcile(estate, fund, opening, rows):
    balance=money(opening); receipts=Decimal(0); expenses=Decimal(0); seen=set()
    if not estate or not fund: raise ValidationError('Fund scope required')
    for r in rows:
        if not live(r): continue
        ref=r.get('reference'); kind=r.get('kind')
        if not ref or ref in seen or r.get('estate')!=estate or r.get('fund')!=fund or r.get('verified') is not True or kind not in ('Receipt','Expense'): raise ValidationError('Invalid fund transaction')
        seen.add(ref); v=money(r['amount'])
        if kind=='Receipt': receipts+=v
        else:
            if not r.get('authority_reference'): raise ValidationError('Expense requires authority evidence')
            expenses+=v
    return {'opening':balance,'receipts':receipts,'expenses':expenses,'closing':balance+receipts-expenses}
