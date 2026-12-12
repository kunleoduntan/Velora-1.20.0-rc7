"""Pure commercial rules. Call inside an authorized, locked native transaction."""
from calendar import monthrange
from decimal import Decimal, ROUND_HALF_UP
from portfolio.rules import amount, day, ValidationError

CENT=Decimal('0.01')
def money(v): return amount(v).quantize(CENT, rounding=ROUND_HALF_UP)
def percent(v):
    p=amount(v)
    if p>100: raise ValidationError('Percentage exceeds 100')
    return p

def live(r): return r.get('docstatus')!=2 and r.get('status')!='Cancelled'

def validate_lead(r):
    if not str(r.get('lead_name','')).strip() or not (r.get('email') or r.get('phone_number')): raise ValidationError('Lead name and contact required')
    if r.get('status') not in ('New','Contacted','Qualified','Converted','Lost'): raise ValidationError('Invalid lead status')
    if r.get('status')=='Converted' and not r.get('buyer'): raise ValidationError('Converted lead requires buyer')
    if r.get('score') is not None: percent(r['score'])
    if r.get('next_follow_up_date'): day(r['next_follow_up_date'])
    return r

def validate_reservation(r, reservations, allocations, agreements, as_of):
    now=day(as_of); start=day(r['reservation_date']); end=day(r['expiry_date'])
    if not r.get('property') or not (r.get('buyer') or r.get('lead')) or start>end or end<now or r.get('status')!='Active': raise ValidationError('Invalid active reservation')
    money(r.get('reservation_deposit',0))
    for old in reservations:
        if not live(old) or old.get('property')!=r['property'] or (r.get('name') and old.get('name')==r['name']): continue
        if old.get('status')=='Active' and day(old['expiry_date'])>=now and max(start,day(old['reservation_date']))<=min(end,day(old['expiry_date'])): raise ValidationError('Conflicting reservation')
    if any(live(a) and a.get('property')==r['property'] and a.get('status') in ('Allocated','Active','Completed') for a in [*allocations,*agreements]): raise ValidationError('Property already committed')
    return r

def quotation_price(list_price, discount_percent, minimum_price):
    base=money(list_price); floor=money(minimum_price)
    net=money(base*(100-percent(discount_percent))/100)
    if net<=0 or net<floor: raise ValidationError('Price below permitted minimum')
    return net

def validate_quotation(q,reservation,as_of,minimum_price):
    now=day(as_of)
    if not q.get('buyer') or not q.get('property') or day(q['quotation_date'])>now or day(q['valid_until'])<now: raise ValidationError('Invalid or expired quotation')
    if not reservation or not live(reservation) or reservation.get('name')!=q.get('reservation') or reservation.get('property')!=q['property'] or reservation.get('buyer')!=q['buyer'] or reservation.get('status')!='Active' or not day(reservation['reservation_date'])<=now<=day(reservation['expiry_date']): raise ValidationError('Quotation must match active reservation')
    return quotation_price(q['price'],0,minimum_price)

def add_months(d,n):
    y,m=divmod(d.year*12+d.month-1+n,12); m+=1
    return d.replace(year=y,month=m,day=min(d.day,monthrange(y,m)[1]))

def installments(price,plan,start_date):
    total=money(price); start=day(start_date)
    if total<=0: raise ValidationError('Positive price required')
    kind=plan.get('plan_type')
    if kind=='Outright': return [{'due_date':start.isoformat(),'amount':total}]
    if kind!='Installment': raise ValidationError('Milestone/balloon plans require explicit contractual schedule')
    n=amount(plan['number_of_installments']); step={'Monthly':1,'Quarterly':3,'Biannual':6,'Annual':12}.get(plan.get('installment_frequency'))
    if n!=int(n) or not 1<=n<=600 or not step: raise ValidationError('Invalid installment terms')
    n=int(n); down=money(total*percent(plan.get('down_payment_percent',0))/100); balance=total-down
    rows=[{'due_date':start.isoformat(),'amount':down}] if down else []
    if not balance: return rows
    cents=int(balance*100); each,remainder=divmod(cents,n)
    if not each: raise ValidationError('Too many installments for balance')
    rows.extend({'due_date':add_months(start,(i+1)*step).isoformat(),'amount':Decimal(each+(i<remainder))/100} for i in range(n))
    return rows

def validate_agreement(a,q):
    if not q or not live(q) or q.get('status')!='Accepted' or any(not a.get(k) or a[k]!=q.get(k) for k in ('buyer','property')) or money(a['sale_price'])!=money(q['price']) or not day(q['quotation_date'])<=day(a['agreement_date'])<=day(q['valid_until']): raise ValidationError('Agreement must match accepted valid quotation')
    return a

def validate_allocation(a,agreement,existing,minimum_paid,verified_collections):
    if not agreement or not live(agreement) or agreement.get('status') not in ('Active','Completed') or agreement.get('name')!=a.get('sales_agreement') or any(not a.get(k) or a[k]!=agreement.get(k) for k in ('buyer','property')): raise ValidationError('Allocation must match active agreement')
    if day(a['allocation_date'])<day(agreement['agreement_date']): raise ValidationError('Allocation predates agreement')
    if money(verified_collections)<money(minimum_paid): raise ValidationError('Required verified collections not met')
    if any(live(x) and x.get('status')=='Allocated' and x.get('property')==a['property'] and not (a.get('name') and a['name']==x.get('name')) for x in existing): raise ValidationError('Duplicate allocation')
    return a

def commission(structure,eligible_base):
    base=money(eligible_base); kind=structure.get('commission_type')
    if kind=='Percentage': result=money(base*percent(structure['commission_percent'])/100)
    elif kind=='Fixed Amount': result=money(structure['commission_fixed_amount'])
    else: raise ValidationError('Unknown commission type')
    if result>base: raise ValidationError('Commission exceeds eligible base')
    return result
