"""Batch 53 mobile sync execution, retry and conflict orchestration helpers."""
from datetime import datetime,timezone
from hashlib import sha256
import json
from .offline_sync_runtime import payload_checksum, sync_idempotency_key, classify_sync, sync_result

def validate_record(record):
    errors=[]
    if not isinstance(record,dict): errors.append("record must be object"); return False,errors
    for key in ("local_record_id","doctype","payload"):
        if key not in record: errors.append(f"{key} required")
    if not isinstance(record.get("payload"),dict): errors.append("payload must be object")
    return not errors,errors

def prepare_sync_records(device_id,package_id,records):
    if not isinstance(records,list): raise ValueError("records must be a list")
    prepared=[]
    for record in records:
        ok,errors=validate_record(record)
        if not ok: prepared.append({"status":"Rejected","errors":errors,"record":record}); continue
        payload=record["payload"]
        key=sync_idempotency_key(device_id,package_id,record["local_record_id"],payload)
        prepared.append({"status":"Prepared","device_id":device_id,"package_id":package_id,"local_record_id":record["local_record_id"],"doctype":record["doctype"],"payload":payload,"payload_checksum":payload_checksum(payload),"idempotency_key":key,"base_revision":record.get("base_revision")})
    return prepared

def reconcile_sync(adapter,device_id,package_id,records):
    """Adapter provides transactionally classify_and_apply(prepared) for each item."""
    prepared=prepare_sync_records(device_id,package_id,records); results=[]
    for item in prepared:
        if item.get("status")!="Prepared": results.append(item); continue
        try:
            results.append(adapter.classify_and_apply(item))
        except Exception as exc:
            results.append({"status":"Retryable Error","local_record_id":item["local_record_id"],"idempotency_key":item["idempotency_key"],"error":str(exc)})
    counts={s:sum(1 for r in results if r.get("status")==s) for s in ("Accepted","Duplicate","Conflict","Rejected","Retryable Error")}
    return {"package_id":package_id,"device_id":device_id,"total":len(results),"results":results,"counts":counts}

def validate_device_lifecycle_transition(current,target):
    transitions={"Pending":{"Active","Suspended","Revoked"},"Active":{"Suspended","Revoked","Expired"},"Suspended":{"Active","Revoked","Expired"},"Revoked":set(),"Expired":{"Revoked"}}
    return target in transitions.get(current,set())


_mobile_adapter=None
def register_mobile_sync_adapter(adapter):
    global _mobile_adapter
    if not callable(getattr(adapter,"classify_and_apply",None)): raise ValueError("Mobile sync adapter contract invalid")
    _mobile_adapter=adapter
def process_framework_mobile_sync(device_id,package_id,records,package_version=None):
    if _mobile_adapter is None: return {"status":"No Runtime Adapter","package_id":package_id,"device_id":device_id,"results":[]}
    result=reconcile_sync(_mobile_adapter,device_id,package_id,records)
    try:
        from .offline_sync_runtime import sync_idempotency_key
        batch_key=f"offline-sync-batch:{device_id}:{package_id}"
        if callable(getattr(_mobile_adapter,"record_batch",None)):
            _mobile_adapter.record_batch(batch_key,device_id,package_id,result["counts"],result["total"],package_version)
    except Exception as exc:
        result["batch_persistence_error"]=str(exc)
    result["status"]="Completed" if result["counts"].get("Retryable Error",0)==0 else "Completed with Errors"
    return result
