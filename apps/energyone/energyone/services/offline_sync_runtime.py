"""Batch 46: deterministic offline synchronization and conflict handling."""
import hashlib, json
ALLOWED_PACKAGE_STATUSES={"Draft","Prepared","Issued","Expired","Revoked","Synced"}
ALLOWED_SYNC_STATUSES={"Pending","Validated","Accepted","Rejected","Conflict","Duplicate"}
def canonical_payload(payload):
    return json.dumps(payload,sort_keys=True,separators=(",",":"),ensure_ascii=False)
def payload_checksum(payload):
    return hashlib.sha256(canonical_payload(payload).encode("utf-8")).hexdigest()
def sync_idempotency_key(device_id, package_id, local_record_id, payload):
    digest=payload_checksum(payload)
    return f"offline-sync:{device_id}:{package_id}:{local_record_id}:{digest}"
def validate_offline_package(package, payload=None):
    errors=[]
    if not package.get("package_id"): errors.append("package id required")
    if not package.get("device_id"): errors.append("device id required")
    if not package.get("issued_at"): errors.append("issued timestamp required")
    if not package.get("expires_at"): errors.append("expiry timestamp required")
    if package.get("package_version") is None: errors.append("package version required")
    if payload is not None and package.get("payload_checksum")!=payload_checksum(payload): errors.append("payload checksum mismatch")
    if package.get("status") not in ALLOWED_PACKAGE_STATUSES: errors.append("invalid package status")
    return not errors,errors
def classify_sync(package_version, server_version, existing_key=False, base_revision=None, current_revision=None):
    if existing_key: return "Duplicate"
    if package_version!=server_version: return "Rejected"
    if base_revision is not None and current_revision is not None and base_revision!=current_revision: return "Conflict"
    return "Accepted"
def sync_result(status, local_record_id, idempotency_key, reason=None):
    if status not in ALLOWED_SYNC_STATUSES: raise ValueError("unsupported sync status")
    return {"status":status,"local_record_id":local_record_id,"idempotency_key":idempotency_key,"reason":reason}
def validate_conflict_resolution(conflict, resolution, resolved_payload=None):
    if conflict.get("status") not in {"Open","Conflict"}: return False,"conflict is not open"
    if resolution not in {"Keep Server","Keep Local","Merge","Recreate"}: return False,"unsupported resolution"
    if resolution=="Merge" and resolved_payload is None: return False,"merged payload required"
    return True,None
