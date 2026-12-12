"""Pure operational rules; callers must authenticate, scope and lock persisted records."""
from datetime import datetime, time, timedelta
from decimal import Decimal
from commercial.rules import money, live
from portfolio.rules import day, ValidationError, amount
import calendar

def clock(v):
    try:
        t=time.fromisoformat(str(v))
        if t.tzinfo is not None: raise ValueError()
        return t
    except ValueError: raise ValidationError('Invalid local time')

def instant(v):
    try:
        t=datetime.fromisoformat(str(v))
        if t.utcoffset() is None: raise ValueError()
        return t
    except ValueError: raise ValidationError('Offset-aware timestamp required')

def booking(row, facility, booking_type, existing, verified_deposit=0):
    if facility.get('status')!='Operational' or row.get('facility')!=facility.get('name') or booking_type.get('facility')!=row.get('facility') or row.get('booking_type')!=booking_type.get('name') or not row.get('booked_by'): raise ValidationError('Invalid facility or booking party')
    d=day(row['booking_date']); start,end=clock(row['start_time']),clock(row['end_time'])
    if not clock(booking_type['available_from_time'])<=start<end<=clock(booking_type['available_to_time']): raise ValidationError('Outside booking hours')
    duration=Decimal(str((datetime.combine(d,end)-datetime.combine(d,start)).total_seconds()))/3600
    if duration>amount(booking_type['max_duration_hours']): raise ValidationError('Duration exceeds limit')
    for old in existing:
        if live(old) and old.get('status') in ('Pending Approval','Confirmed','Completed') and old.get('facility')==row['facility'] and day(old['booking_date'])==d and max(start,clock(old['start_time']))<min(end,clock(old['end_time'])): raise ValidationError('Conflicting booking')
    required=money(booking_type.get('deposit_required',0)); paid=money(verified_deposit)
    if row.get('status')=='Confirmed' and paid<required: raise ValidationError('Insufficient verified deposit')
    return {'duration_hours':duration,'rate_charged':money(booking_type['rate_per_slot']),'deposit_paid':paid,'deposit_required':required}

def next_due(completed, frequency):
    d=day(completed)
    if frequency=='Weekly': return d+timedelta(days=7)
    months={'Monthly':1,'Quarterly':3,'Biannual':6,'Annual':12}.get(frequency)
    if months is None: raise ValidationError('Unsupported frequency')
    y,m=divmod(d.year*12+d.month-1+months,12); m+=1
    return d.replace(year=y,month=m,day=min(d.day,calendar.monthrange(y,m)[1]))

def work_order_cost(row, verified_materials, verified_labour):
    if not (row.get('property') or row.get('facility')): raise ValidationError('Work location required')
    seen=set(); total=Decimal(0)
    for line in verified_materials:
        if not line.get('reference') or line['reference'] in seen or not line.get('verified'): raise ValidationError('Invalid or repeated material source')
        seen.add(line['reference']); total+=money(line['amount'])
    labour=money(verified_labour)
    if row.get('status')=='Completed' and (not row.get('completed_date') or not row.get('work_notes')): raise ValidationError('Completion evidence required')
    return {'materials_cost':total,'labour_cost':labour,'total_cost':total+labour}

def sla_summary(orders, as_of):
    now=instant(as_of); result={'completed_on_time':0,'completed_late':0,'open_overdue':0,'open_not_due':0}
    for r in orders:
        if not live(r): continue
        due=instant(r['sla_due_by'])
        if r.get('status')=='Completed':
            end=instant(r['completed_date'])
            if end>now: raise ValidationError('Completion after reporting cutoff')
            key='completed_on_time' if end<=due else 'completed_late'
        else: key='open_overdue' if now>due else 'open_not_due'
        result[key]+=1
    return result

def visitor_entry(pass_record, visitor, property_id, at):
    now=instant(at)
    if not live(pass_record) or pass_record.get('status')!='Active' or pass_record.get('visitor')!=visitor or pass_record.get('property')!=property_id or pass_record.get('entry_time') or not instant(pass_record['valid_from'])<=now<instant(pass_record['valid_until']): raise ValidationError('Pass invalid for entry')
    return {'entry_time':now.isoformat(),'status':'Used'}

def vehicle_event(vehicle, direction, at, previous=None):
    now=instant(at)
    if direction not in ('Entry','Exit') or not vehicle.get('plate_number') or (direction=='Entry' and vehicle.get('is_blacklisted')): raise ValidationError('Invalid vehicle movement')
    if previous and (previous.get('vehicle')!=vehicle.get('name') or previous.get('direction')==direction or instant(previous['timestamp'])>=now): raise ValidationError('Invalid movement sequence')
    if not previous and direction=='Exit': raise ValidationError('Entry evidence required')
    return {'vehicle':vehicle.get('name'),'direction':direction,'timestamp':now.isoformat()}

def complaint(row):
    if not all(row.get(k) for k in ('property','category','description')): raise ValidationError('Complaint details required')
    if row.get('is_anonymous') and (row.get('complainant_name') or row.get('complainant_contact')): raise ValidationError('Anonymous complaint contains identity')
    if row.get('status') in ('Resolved','Closed') and not row.get('resolution_notes'): raise ValidationError('Resolution required')
    if row.get('satisfaction_rating') not in (None,'',1,2,3,4,5,'1','2','3','4','5'): raise ValidationError('Invalid rating')
    return True

def poll_vote(poll, respondent, option, at, existing, eligible):
    if not eligible or not respondent or poll.get('status')!='Active' or not day(poll['start_date'])<=day(at)<=day(poll['end_date']): raise ValidationError('Vote not eligible')
    if option not in [o['option_text'] for o in poll['options']]: raise ValidationError('Unknown option')
    if any(live(r) and r.get('poll')==poll.get('name') and r.get('respondent')==respondent for r in existing): raise ValidationError('Duplicate vote')
    return True
