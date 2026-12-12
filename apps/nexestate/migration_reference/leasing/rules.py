"""Pure lease controls; inputs must be verified by authorized native adapters."""
from decimal import Decimal
from datetime import timedelta
from commercial.rules import money, percent, live, add_months
from portfolio.rules import day, ValidationError

def landlord(r):
    if not r.get('landlord_name') or r.get('landlord_type') not in ('Individual','Corporate') or r.get('status')!='Active': raise ValidationError('Active identifiable landlord required')
    for k in ('management_fee_percent','agency_commission_percent'): percent(r.get(k,0))
    return r

def application(r):
    if not r.get('applicant_name') or not r.get('property') or not (r.get('email') or r.get('mobile_number')): raise ValidationError('Applicant, property and contact required')
    day(r['application_date'])
    if r.get('status') not in ('Applied','Under Review','Approved','Rejected'): raise ValidationError('Invalid status')
    if r.get('status')=='Approved' and (not r.get('tenant') or r.get('background_verification_status')!='Cleared'): raise ValidationError('Approved tenant requires cleared screening and tenant link')
    if r.get('status')=='Rejected' and not r.get('rejection_reason'): raise ValidationError('Rejection reason required')
    return r

def lease(r, existing):
    start,end=day(r['lease_start_date']),day(r['lease_end_date'])
    if start>end or not all(r.get(k) for k in ('tenant','property','landlord')) or money(r['rent_amount'])<=0: raise ValidationError('Invalid lease')
    money(r.get('security_deposit_amount',0))
    for old in existing:
        if live(old) and old.get('status')=='Active' and old.get('property')==r['property'] and not (r.get('name') and old.get('name')==r['name']) and max(start,day(old['lease_start_date']))<=min(end,day(old['lease_end_date'])): raise ValidationError('Overlapping active lease')
    return r

def schedule(r):
    lease(r,[]); start,end=day(r['lease_start_date']),day(r['lease_end_date'])
    step={'Monthly':1,'Quarterly':3,'Biannual':6,'Annual':12}.get(r.get('billing_cycle'))
    if r.get('billing_cycle')=='Custom': step=r.get('custom_cycle_months')
    if type(step) is not int or not 1<=step<=120: raise ValidationError('Invalid billing cycle')
    rows=[]; i=0
    while True:
        due=add_months(start,i*step)
        if due>end: break
        next_due=add_months(start,(i+1)*step)
        if next_due-timedelta(days=1)>end: raise ValidationError('Partial cycle requires explicit contractual amount')
        rows.append({'due_date':due.isoformat(),'amount':money(r['rent_amount'])}); i+=1
        if i>1200: raise ValidationError('Schedule exceeds limit')
    return rows

def escalated_rent(base,rule):
    base=money(base)
    if rule.get('escalation_type')=='Percentage': return money(base*(1+percent(rule['escalation_percent'])/100))
    if rule.get('escalation_type')=='Fixed Amount': return money(base+money(rule['escalation_fixed_amount']))
    raise ValidationError('Invalid escalation rule')

def invoice(schedule_row, invoices, late_fee=0, waiver=0, verified_paid=0):
    if not schedule_row.get('name') or not live(schedule_row): raise ValidationError('Active schedule reference required')
    if any(live(x) and x.get('rent_schedule')==schedule_row['name'] for x in invoices): raise ValidationError('Duplicate rent invoice')
    gross=money(schedule_row['amount'])+money(late_fee); waived=money(waiver); paid=money(verified_paid)
    if waived>gross or paid>gross-waived: raise ValidationError('Excess waiver or payment; allocate excess separately')
    return {'total_amount':gross-waived,'outstanding_amount':gross-waived-paid}

def deposit_balance(received, refunded=0, applied=0):
    balance=money(received)-money(refunded)-money(applied)
    if balance<0: raise ValidationError('Deposit overdrawn')
    return balance

def settlement(owner, receipts, deductions, settled_refs=()):
    """Only verified source rows; deductions must have contractual authority evidence."""
    seen=set(settled_refs); totals={'receipt':Decimal(0),'deduction':Decimal(0)}
    for kind,rows in [('receipt',receipts),('deduction',deductions)]:
        for r in rows:
            if not live(r): continue
            ref=r.get('reference')
            if not ref or ref in seen or r.get('landlord')!=owner or r.get('verified') is not True or (kind=='deduction' and not r.get('authority_reference')): raise ValidationError('Invalid, duplicate or unauthorized settlement source')
            seen.add(ref); totals[kind]+=money(r['amount'])
    net=totals['receipt']-totals['deduction']
    if net<0: raise ValidationError('Negative settlement requires separate owner receivable review')
    return {'rent_received':totals['receipt'],'deductions':totals['deduction'],'net_payable':net}
