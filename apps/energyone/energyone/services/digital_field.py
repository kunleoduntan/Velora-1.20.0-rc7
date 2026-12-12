"""Batch 30 deterministic offline capture/synchronization helpers."""
import hashlib, json

def canonical_payload(payload):
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

def payload_checksum(payload):
    return hashlib.sha256(canonical_payload(payload).encode("utf-8")).hexdigest()

def validate_offline_package(package, now=None):
    errors=[]
    if not isinstance(package, dict): errors.append("package must be an object"); return False, errors
    if not package.get("package_id"): errors.append("package_id is required")
    if not isinstance(package.get("records", []), list): errors.append("records must be a list")
    expected=package.get("checksum")
    if expected and expected != payload_checksum(package.get("payload", package.get("records", []))): errors.append("checksum mismatch")
    if package.get("version", 0) < 1: errors.append("version must be >= 1")
    return not errors, errors

def sync_idempotency_key(session_id, record_key, version):
    raw=f"{session_id}|{record_key}|{version}"
    return hashlib.sha256(raw.encode()).hexdigest()

def classify_sync_conflict(local_version, server_version, local_payload=None, server_payload=None):
    if local_version == server_version and local_payload == server_payload: return "Duplicate"
    if local_version != server_version: return "Version Mismatch"
    if local_payload != server_payload: return "Concurrent Edit"
    return "No Conflict"
