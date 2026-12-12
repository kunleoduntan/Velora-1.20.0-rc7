"""Pure authorization and automation rules. Inputs must come from trusted server records."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from portfolio.rules import ValidationError, day
from investment.rules import signed

ROLE_KINDS = {
 'landlord': {'owner_statement','owner_settlement','property_performance'},
 'investor': {'investment_statement','property_performance'},
 'tenant': {'lease','rent_invoice','maintenance_request','visitor_pass'},
 'resident': {'utility_bill','service_charge','maintenance_request','visitor_pass'},
 'buyer': {'sales_agreement','payment_schedule','handover'},
 'contractor': {'work_order'},
 'sales_agent': {'assigned_lead','reservation'},
 'security': {'gate_pass','vehicle_access'},
}

def portal_allowed(principal, grant, record, as_of):
    """Exact record grant, tenant/database scope, and role allowlist; default deny."""
    if principal.get('active') is not True or grant.get('active') is not True: return False
    if record.get('docstatus') == 2 or record.get('status') == 'Cancelled': return False
    if not principal.get('user') or not principal.get('database'): return False
    if grant.get('user') != principal['user']: return False
    if not (grant.get('database') == record.get('database') == principal['database']): return False
    if not record.get('estate') or grant.get('estate') != record['estate']: return False
    if not record.get('id') or grant.get('record_id') != record['id']: return False
    if grant.get('kind') != record.get('kind') or record.get('kind') not in ROLE_KINDS.get(grant.get('role'),set()): return False
    try: return day(grant['start']) <= day(as_of) <= day(grant['end'])
    except (KeyError, ValueError, TypeError, ValidationError): return False

def due_notifications(rows, as_of, existing_keys=()):
    """Produce deterministic candidates, not send notifications or persist jobs."""
    now=day(as_of); seen=set(existing_keys); out=[]
    for r in rows:
        if r.get('docstatus') == 2 or r.get('status') in ('Cancelled','Closed','Completed'): continue
        if r.get('owner_active') is not True or not r.get('owner'): continue
        if not all(r.get(k) for k in ('database','kind','reference','due_date')): raise ValidationError('Incomplete due item')
        due=day(r['due_date'])
        if due>now: continue
        key=sha256(json.dumps([r['database'],r['kind'],r['reference'],due.isoformat(),r['owner']],separators=(',',':')).encode()).hexdigest()
        if key in seen: continue
        seen.add(key); out.append(dict(key=key,recipient=r['owner'],reference=r['reference'],kind=r['kind'],due_date=due.isoformat()))
    return out

def retry_delay(attempt, maximum=5, base=60, cap=3600):
    if any(type(v) is not int or v<1 for v in (attempt,maximum,base,cap)): raise ValidationError('Invalid retry configuration')
    if attempt>=maximum: return None
    return min(cap,base*2**min(attempt-1,63))

def telemetry_alert(reading, baseline, threshold_percent):
    """Only verified measurements generate a threshold candidate; no billing."""
    if reading.get('verified') is not True or not reading.get('meter') or not reading.get('reference'): raise ValidationError('Unverified reading')
    actual,base,threshold=map(signed,(reading.get('consumption'),baseline,threshold_percent))
    if actual<0 or base<=0 or threshold<=0: raise ValidationError('Invalid consumption baseline or threshold')
    change=(actual-base)/base*100
    return dict(meter=reading['meter'],reference=reading['reference'],change_percent=change,alert=change>=threshold)
