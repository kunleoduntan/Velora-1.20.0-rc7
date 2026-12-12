"""Batch 52 durable event queue contract, retry policy and worker."""
from datetime import datetime,timezone,timedelta
from hashlib import sha256
import json
ALLOWED_STATUSES={"Queued","Processing","Succeeded","Failed","Dead Letter","Cancelled"}
def canonical(payload): return json.dumps(payload,sort_keys=True,separators=(",",":"),ensure_ascii=False)
def make_event_key(event_type,source_system,source_reference,payload,explicit=None):
    if explicit: return str(explicit)
    material=f"{event_type}|{source_system or ''}|{source_reference or ''}|{sha256(canonical(payload).encode()).hexdigest()}"
    return sha256(material.encode()).hexdigest()
def retry_delay(attempt,base=30,maximum=3600): return min(maximum,max(0,base)*(2**max(0,int(attempt)-1)))
def next_retry(attempt,now=None,base=30,maximum=3600):
    now=now or datetime.now(timezone.utc); return now+timedelta(seconds=retry_delay(attempt,base,maximum))
def validate_event(event):
    errors=[]
    if not event.get("event_type"): errors.append("event_type required")
    if not isinstance(event.get("payload"),dict): errors.append("payload must be an object")
    if event.get("event_status") not in ALLOWED_STATUSES: errors.append("invalid event status")
    if event.get("max_attempts",5)<1: errors.append("max_attempts must be positive")
    return not errors,errors

def process_queue_tick(adapter,handlers,now=None,limit=50):
    now=now or datetime.now(timezone.utc); processed=0; errors=[]
    for event in adapter.claim_due_events(now,limit):
        key=event.get("event_key"); handler=handlers.get(event.get("event_type"))
        if not callable(handler):
            adapter.fail_event(key,"No handler registered",now=now,dead_letter=True); errors.append(key+": no handler"); continue
        try:
            result=handler(event)
            adapter.complete_event(key,result,now=now); processed+=1
        except Exception as exc:
            adapter.fail_event(key,str(exc),now=now); errors.append(key+": "+str(exc))
    return {"status":"Completed" if not errors else "Completed with Errors","processed":processed,"errors":errors}

_event_adapter=None
_event_handlers={}
def register_event_queue_adapter(adapter):
    global _event_adapter
    if not callable(getattr(adapter,"claim_due_events",None)) or not callable(getattr(adapter,"complete_event",None)) or not callable(getattr(adapter,"fail_event",None)):
        raise ValueError("Queue adapter does not satisfy event worker contract")
    _event_adapter=adapter
def register_event_handler(event_type,handler):
    if not event_type or not callable(handler): raise ValueError("event handler registration invalid")
    _event_handlers[event_type]=handler
def process_framework_event_queue(now=None,limit=50):
    if _event_adapter is None or not _event_handlers: return {"status":"No Runtime Adapter","processed":0,"errors":[]}
    return process_queue_tick(_event_adapter,_event_handlers,now,limit)
