"""Batch 73: controlled management action lifecycle transitions and monitoring."""
from datetime import date
DEFAULT_TRANSITIONS={"Proposed":{"Open","Cancelled"},"Open":{"In Progress","On Hold","Cancelled"},"In Progress":{"On Hold","Completed","Open","Cancelled"},"On Hold":{"Open","In Progress","Cancelled"},"Completed":{"Reopened"},"Reopened":{"Open","In Progress","Cancelled"},"Cancelled":set()}
def transition_action(action,target_status,*,rules=None,actor=None,today=None,approval=None,reason=None):
    row=dict(action or {}); current=row.get("status","Proposed"); allowed=set((rules or DEFAULT_TRANSITIONS).get(current,set())); approval=dict(approval or {}); errors=[]
    if target_status not in allowed: errors.append(f"transition {current} -> {target_status} is not allowed")
    if current=="Proposed" and target_status=="Open" and row.get("approval_required",True) and approval.get("status")!="Approved" and row.get("approval_state")!="Approved": errors.append("approval required to activate proposed action")
    if target_status=="Completed" and row.get("approval_required",True) and row.get("approval_state") not in {"Approved","Not Required"}: errors.append("action approval is required before completion")
    if target_status=="Completed" and row.get("completion_evidence_required") and not (row.get("completion_evidence") or reason): errors.append("completion evidence is required")
    if errors: return {"valid":False,"accepted":False,"action":row,"errors":errors,"event":None}
    before=current; row["status"]=target_status
    if target_status=="Open" and approval.get("status")=="Approved": row["approval_state"]="Approved"
    if target_status=="Completed": row["completed_at"]=row.get("completed_at") or (today or date.today().isoformat()); row["completion_evidence"]=row.get("completion_evidence") or reason
    if target_status=="Reopened": row["completed_at"]=None
    event={"action_id":row.get("action_id"),"from_status":before,"to_status":target_status,"actor":actor,"reason":reason,"event_type":"Action Lifecycle Transition"}
    return {"valid":True,"accepted":True,"action":row,"errors":[],"event":event}
def lifecycle_monitor(actions,*,today=None,escalation_rules=None):
    today=today or date.today().isoformat(); rules=dict(escalation_rules or {}); rows=[dict(a or {}) for a in actions or []]
    overdue=[a for a in rows if a.get("due_date") and a["due_date"]<today and a.get("status") not in {"Completed","Cancelled"}]; unassigned=[a for a in rows if not a.get("owner") and a.get("status") not in {"Completed","Cancelled"}]
    escalations=[{"action_id":a.get("action_id"),"priority":a.get("priority","Medium"),"reason":"Overdue","eligible":bool(rules.get("overdue_enabled",True))} for a in overdue]
    return {"total":len(rows),"overdue_count":len(overdue),"overdue_actions":overdue,"unassigned_count":len(unassigned),"unassigned_actions":unassigned,"escalations":escalations,"escalation_policy":rules,"automation_safe":True,"requires_framework_workflow_for_approval":True}
def lifecycle_metrics(actions):
    rows=[dict(a or {}) for a in actions or []]; done=sum(a.get("status")=="Completed" for a in rows)
    return {"total":len(rows),"completed":done,"open":sum(a.get("status") not in {"Completed","Cancelled"} for a in rows),"completion_rate":round(done/len(rows)*100,2) if rows else 0.0}
