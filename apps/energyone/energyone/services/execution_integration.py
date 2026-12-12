"""Batch 72: controlled operational execution integration contracts."""
from hashlib import sha256
import json
from datetime import datetime, timezone
VALID_EXECUTION_STATES = {"Draft", "Ready", "Pending Approval", "Approved", "Queued", "Executing", "Succeeded", "Failed", "Cancelled", "Blocked"}
def _request_payload(action, operation=None, context=None):
    row=dict(action or {}); op=operation or row.get("operation") or row.get("recommended_operation") or row.get("execution_operation") or "operational_action"
    return {"action_id":row.get("action_id"),"operation":op,"target":row.get("target"),"parameters":dict(row.get("parameters") or {}),"context":dict(context or {})}
def execution_request(action, *, operation=None, context=None, approval_required=None):
    row=dict(action or {}); payload=_request_payload(row,operation,context); canonical=json.dumps(payload,sort_keys=True,separators=(",",":"),default=str); key="energyone-exec:"+sha256(canonical.encode()).hexdigest()
    errors=[]
    if not payload["action_id"]: errors.append("action_id is required")
    if not payload["operation"]: errors.append("operation is required")
    if row.get("status") in {"Completed","Cancelled"}: errors.append("completed or cancelled actions cannot be executed")
    required=bool(row.get("approval_required",True) if approval_required is None else approval_required); approval=row.get("approval_state","Pending" if required else "Not Required")
    if required and approval not in {"Approved","Not Required"}: errors.append("approval is required before execution")
    if row.get("execution_enabled") is not True: errors.append("execution must be explicitly enabled")
    return {"request_key":key,"payload":payload,"valid":not errors,"errors":errors,"status":"Ready" if not errors else "Blocked","approval_required":required,"approval_state":approval,"created_at":datetime.now(timezone.utc).isoformat(),"safe_default":"Not Executed"}
def validate_execution_result(request,result):
    result=dict(result or {})
    if not request or not request.get("valid"): return {"valid":False,"status":"Blocked","errors":["execution request is not valid"]}
    status=result.get("status")
    if status not in {"Accepted","Succeeded","Failed","Cancelled"}: return {"valid":False,"status":"Blocked","errors":["result status must be Accepted, Succeeded, Failed or Cancelled"]}
    return {"valid":True,"status":status,"errors":[],"result":result,"request_key":request.get("request_key"),"completed_at":datetime.now(timezone.utc).isoformat()}
def prepare_execution_request(action, *, permission_granted=False, executor=None, approval=None, context=None):
    row=dict(action or {}); approval=dict(approval or {}); approved=approval.get("status")=="Approved" or row.get("approval_state")=="Approved" or not row.get("approval_required",True)
    payload=_request_payload(row,context=context); required=bool(row.get("approval_required",True)); errors=[]
    if not payload.get("action_id"): errors.append("action_id is required")
    if row.get("status") in {"Completed","Cancelled"}: errors.append("terminal actions cannot be executed")
    if required and not approved: errors.append("approved authorization is required")
    if not permission_granted: errors.append("execution permission is required")
    if not executor: errors.append("executor identity is required")
    canonical=json.dumps(payload,sort_keys=True,separators=(",",":"),default=str); key=sha256(canonical.encode()).hexdigest()
    req={"valid":not errors,"request_key":key,"payload":payload,"errors":errors,"safe_default":"Not Executed"}
    return {"ready":not errors,"dispatched":False,"execution_enabled":False,"idempotency_key":key,"request":req,"executor":executor,"errors":errors,"status":"Prepared" if not errors else "Blocked","safe_default":"Not Dispatched"}
