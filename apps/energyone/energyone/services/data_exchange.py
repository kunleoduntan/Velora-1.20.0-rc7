"""Batch 34 safe data exchange validation and deterministic run keys."""
import json,hashlib
SUPPORTED_FORMATS={"JSON","CSV","XML","Other"}
SUPPORTED_DIRECTIONS={"Inbound","Outbound","Bidirectional"}
def parse_object(value,label):
    if isinstance(value,dict): return value
    try: obj=json.loads(value or "{}")
    except (TypeError,json.JSONDecodeError) as exc: raise ValueError(f"{label} must be valid JSON") from exc
    if not isinstance(obj,dict): raise ValueError(f"{label} must be a JSON object")
    return obj
def validate_contract(contract):
    errors=[]
    if contract.get("direction") not in SUPPORTED_DIRECTIONS: errors.append("invalid direction")
    if contract.get("payload_format") not in SUPPORTED_FORMATS: errors.append("unsupported payload format")
    if not contract.get("contract_code"): errors.append("contract_code is required")
    for key in ("schema_json","mapping_json"):
        try: parse_object(contract.get(key),key)
        except ValueError as exc: errors.append(str(exc))
    if contract.get("endpoint_reference") and not contract.get("auth_profile_reference"): errors.append("endpoint reference requires an auth profile reference")
    return not errors,errors
def exchange_idempotency_key(contract_code,direction,source_key):
    return hashlib.sha256(f"{contract_code}|{direction}|{source_key}".encode()).hexdigest()
def validate_run_counts(received,accepted,rejected):
    if min(received,accepted,rejected)<0: return False,"counts must be nonnegative"
    if accepted+rejected>received: return False,"accepted and rejected counts cannot exceed received"
    return True,None
def payload_checksum(payload):
    if isinstance(payload,bytes): raw=payload
    else: raw=json.dumps(payload,sort_keys=True,separators=(",",":"),default=str).encode()
    return hashlib.sha256(raw).hexdigest()
