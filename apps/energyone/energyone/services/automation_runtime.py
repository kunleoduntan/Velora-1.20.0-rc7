"""Batch 51: configurable operational automation runtime with adapter persistence."""
from datetime import datetime, timezone, timedelta
from hashlib import sha256
import json

ALLOWED_ACTIONS={"Create Operational Exception","Create Follow-up Record","Create Notification","Invoke Framework Workflow"}
ALLOWED_OPERATORS={"eq","ne","gt","gte","lt","lte","contains","in","exists"}

def canonical(value): return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False)
def event_key(event):
    supplied=event.get("event_key") or event.get("event_id")
    if supplied: return str(supplied)
    body={k:v for k,v in event.items() if k not in {"received_at"}}
    return sha256(canonical(body).encode()).hexdigest()
def idempotency_key(rule, event):
    strategy=rule.get("idempotency_strategy") or "Source Event"
    if strategy=="Source Record":
        value=f"{event.get('source_doctype','')}/{event.get('source_reference','')}"
    elif strategy=="Custom Key":
        expression=rule.get("custom_key_expression")
        value=str(event.get("custom_key") or expression or event_key(event))
    else: value=event_key(event)
    return f"energyone-automation:{rule.get('name') or rule.get('rule_id')}:{value}"

def evaluate_condition(condition, payload):
    if not condition: return True
    if not isinstance(condition,dict): raise ValueError("Condition must be an object")
    if "all" in condition: return all(evaluate_condition(x,payload) for x in condition["all"])
    if "any" in condition: return any(evaluate_condition(x,payload) for x in condition["any"])
    field=condition.get("field"); op=condition.get("operator"); expected=condition.get("value")
    if not field or op not in ALLOWED_OPERATORS: raise ValueError("Unsupported condition expression")
    actual=payload.get(field); exists=field in payload
    if op=="exists": return exists is bool(expected)
    if op=="eq": return actual==expected
    if op=="ne": return actual!=expected
    if op=="gt": return actual is not None and actual>expected
    if op=="gte": return actual is not None and actual>=expected
    if op=="lt": return actual is not None and actual<expected
    if op=="lte": return actual is not None and actual<=expected
    if op=="contains": return expected in actual if actual is not None else False
    if op=="in": return actual in expected
    return False

def validate_rule(rule):
    errors=[]
    if not rule.get("enabled",True): return True,[]
    if not rule.get("name") and not rule.get("rule_id"): errors.append("rule identity required")
    if not rule.get("trigger_event"): errors.append("trigger event required")
    if rule.get("action_type") not in ALLOWED_ACTIONS: errors.append("unsupported action type")
    if rule.get("max_attempts",3)<1: errors.append("max attempts must be positive")
    if rule.get("cooldown_minutes",0)<0: errors.append("cooldown cannot be negative")
    try: evaluate_condition(rule.get("condition") or {},{})
    except Exception as exc: errors.append(str(exc))
    return not errors,errors

def execute_event(event, rules, persistence, action_handlers, now=None):
    """Process matching rules; persistence must claim/save executions atomically."""
    current=now or datetime.now(timezone.utc); outcomes=[]; key=event_key(event)
    for rule in rules:
        if not rule.get("enabled",True) or rule.get("trigger_event")!=event.get("event_type"): continue
        if rule.get("trigger_doctype") and event.get("source_doctype") and rule.get("trigger_doctype")!=event.get("source_doctype"): continue
        ok,errors=validate_rule(rule)
        if not ok: outcomes.append({"rule":rule.get("name"),"status":"Invalid","errors":errors}); continue
        condition=rule.get("condition") or {}
        payload=event.get("payload") or {}
        try: matches=evaluate_condition(condition,payload)
        except Exception as exc: outcomes.append({"rule":rule.get("name"),"status":"Invalid Condition","error":str(exc)}); continue
        if not matches: outcomes.append({"rule":rule.get("name"),"status":"Skipped","reason":"condition false"}); continue
        ik=idempotency_key(rule,event)
        claim={"rule":rule,"event":event,"event_key":key,"idempotency_key":ik,"status":"Running","started_at":current.isoformat(),"attempt_number":1}
        if persistence.claim_execution(claim) is False:
            outcomes.append({"rule":rule.get("name"),"status":"Duplicate","idempotency_key":ik}); continue
        handler=action_handlers.get(rule.get("action_type"))
        if not callable(handler):
            persistence.finish_execution(ik,"Failed",{"error":"action handler not registered"},"Action handler unavailable")
            outcomes.append({"rule":rule.get("name"),"status":"Failed","error":"action handler not registered"}); continue
        try:
            result=handler(rule,event)
            persistence.finish_execution(ik,"Succeeded",result,None)
            outcomes.append({"rule":rule.get("name"),"status":"Succeeded","result":result})
        except Exception as exc:
            persistence.finish_execution(ik,"Failed",None,str(exc))
            outcomes.append({"rule":rule.get("name"),"status":"Failed","error":str(exc)})
    return {"event_key":key,"processed":len(outcomes),"outcomes":outcomes}


_automation_persistence=None
_automation_handlers={}
def register_automation_persistence(adapter):
    global _automation_persistence
    if not callable(getattr(adapter,"claim_execution",None)) or not callable(getattr(adapter,"finish_execution",None)):
        raise ValueError("Automation persistence adapter contract invalid")
    _automation_persistence=adapter
def register_automation_action(action_type,handler):
    if action_type not in ALLOWED_ACTIONS or not callable(handler): raise ValueError("Invalid automation handler registration")
    _automation_handlers[action_type]=handler
def process_operational_automation_event(event, rules=None, now=None):
    if _automation_persistence is None: return {"status":"No Runtime Adapter","outcomes":[]}
    if rules is None:
        rules=_automation_persistence.load_enabled_rules(event.get("event_type"))
    return execute_event(event,rules,_automation_persistence,_automation_handlers,now)
