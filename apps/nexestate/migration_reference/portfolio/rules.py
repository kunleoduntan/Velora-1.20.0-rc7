"""Framework-independent domain rules; persistence and authorization belong to native adapters."""
from datetime import date
from decimal import Decimal, InvalidOperation

class ValidationError(ValueError): pass

def amount(value):
    try: n = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError): raise ValidationError('Invalid numeric value')
    if not n.is_finite() or n < 0: raise ValidationError('Expected finite nonnegative value')
    return n

def day(value):
    try: return date.fromisoformat(value) if isinstance(value,str) else date.fromisoformat(value.isoformat())
    except (ValueError, AttributeError, TypeError): raise ValidationError('Expected ISO date')

def validate_property(record, lookup):
    if not record.get('property_id') or not record.get('estate'): raise ValidationError('Property ID and estate required')
    for field in ('land_size_sqm','building_size_sqm','number_of_rooms','bedrooms','bathrooms','parking_spaces'):
        if record.get(field) not in (None,''): amount(record[field])
    for field, parent in [('phase','Estate Phase'),('zone','Estate Zone'),('street','Estate Street'),('building','Estate Building')]:
        if record.get(field):
            linked=lookup(parent,record[field])
            if not linked or linked.get('estate') != record['estate']: raise ValidationError(f'{field} belongs to another estate or is missing')
            upstream={'zone':'phase','street':'zone','building':'street'}.get(field)
            if upstream and record.get(upstream) and linked.get(upstream)!=record[upstream]: raise ValidationError(f'{field} conflicts with {upstream}')
    if record.get('floor'):
        floor=lookup('Estate Floor',record['floor'])
        if not floor or not record.get('building') or floor.get('building')!=record['building']: raise ValidationError('Floor does not belong to building')
    if bool(record.get('current_owner')) != bool(record.get('owner_type')): raise ValidationError('Owner and owner type must be supplied together')
    if record.get('current_owner') and not lookup(record['owner_type'],record['current_owner']): raise ValidationError('Owner not found')
    return record

def validate_periods(rows):
    intervals=[]
    for row in rows:
        start=day(row['from_date']); end=day(row['to_date']) if row.get('to_date') else date.max
        if end<start: raise ValidationError('Period ends before start')
        intervals.append((start,end))
    intervals.sort()
    for previous,current in zip(intervals,intervals[1:]):
        if current[0]<=previous[1]: raise ValidationError('Overlapping periods')
    return intervals

def latest_valuation(rows, as_of):
    cutoff=day(as_of); eligible=[]
    for row in rows:
        d=day(row['valuation_date']); v=amount(row['valuation_amount'])
        if v<=0 or not row.get('valuer'): raise ValidationError('Positive valuation and valuer required')
        if d<=cutoff: eligible.append((d,v))
    if len({d for d,v in eligible})!=len(eligible): raise ValidationError('Ambiguous valuations on same date')
    if not eligible: return None
    d,v=max(eligible); return {'last_valuation_date':d.isoformat(),'current_valuation':v}

def title_review(documents, as_of):
    cutoff=day(as_of); result=[]
    for doc in documents:
        if not doc.get('document_type') or not doc.get('attachment'): raise ValidationError('Document type and evidence required')
        expiry=day(doc['expiry_date']) if doc.get('expiry_date') else None
        result.append({'document_type':doc['document_type'],'status':'Expired' if expiry and expiry<cutoff else 'Due within 30 days' if expiry and (expiry-cutoff).days<=30 else 'Recorded','expiry_date':expiry.isoformat() if expiry else None})
    return result

def development_progress(milestones):
    total=Decimal(0); earned=Decimal(0)
    for row in milestones:
        weight=amount(row['weight']); progress=amount(row['progress_percent'])
        if progress>100 or weight<=0: raise ValidationError('Invalid milestone weight or progress')
        if progress and not row.get('evidence_reference'): raise ValidationError('Progress evidence required')
        total+=weight; earned+=weight*progress
    if total!=100: raise ValidationError('Milestone weights must total 100')
    return earned/total

def validate_handover(record):
    for field in ('property','recipient','inspection_reference','handover_date','acceptance_reference'):
        if not record.get(field): raise ValidationError(f'Missing {field}')
    day(record['handover_date'])
    if record.get('unresolved_critical_defects'): raise ValidationError('Critical defects unresolved')
    return record

def portfolio_summary(records):
    counts={}; seen=set()
    for row in records:
        if row.get('docstatus')==2: continue
        key=row['property_id']
        if key in seen: raise ValidationError('Duplicate property ID')
        seen.add(key); status=row['status']; counts[status]=counts.get(status,0)+1
    return {'total':len(seen),'by_status':counts}
