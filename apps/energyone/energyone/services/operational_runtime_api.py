"""Batch 49: operation API helpers and adapter contracts."""
from datetime import datetime, timezone
from hashlib import sha256
import json

ALLOWED_OPERATIONAL_DOCTYPES = {
    "Meter Reading", "Tank Measurement", "Production Daily Report", "Well Production Report",
    "Pipeline Inspection", "Equipment Operational Log", "HSE Incident", "Maintenance Work Order",
}

def validate_operational_payload(doctype, payload):
    errors=[]
    if doctype not in ALLOWED_OPERATIONAL_DOCTYPES:
        errors.append("doctype is not in the operational API allowlist")
    if not isinstance(payload, dict):
        errors.append("payload must be an object")
    elif not payload:
        errors.append("payload must not be empty")
    return not errors, errors

def canonical_payload(payload):
    return json.dumps(payload,sort_keys=True,separators=(",",":"),ensure_ascii=False)

def operational_request_key(doctype, payload, request_id=None):
    digest=sha256(canonical_payload(payload).encode()).hexdigest()
    return f"energyone-op:{doctype}:{request_id or digest}"

def runtime_health(adapter_status=None):
    status=adapter_status or {}
    return {
        "application":"EnergyOne",
        "runtime":"operational API",
        "timestamp":datetime.now(timezone.utc).isoformat(),
        "adapters":status,
        "ready":bool(status) and all(v in {"Ready","Connected"} for v in status.values()),
    }
