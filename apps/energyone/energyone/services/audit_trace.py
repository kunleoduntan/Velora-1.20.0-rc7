"""Batch 43: operational audit redaction, hashes and trace validation."""
import hashlib,json
DEFAULT_SENSITIVE={"password","token","secret","api_key","authorization","credential","private_key"}
def redact_snapshot(value, sensitive_fields=None):
    sensitive={x.lower() for x in (sensitive_fields or DEFAULT_SENSITIVE)}
    if isinstance(value,dict):
        out={}
        for k,v in value.items():
            out[k]="[REDACTED]" if str(k).lower() in sensitive or any(x in str(k).lower() for x in sensitive) else redact_snapshot(v,sensitive)
        return out
    if isinstance(value,list): return [redact_snapshot(v,sensitive) for v in value]
    return value
def audit_integrity_hash(event):
    canonical=json.dumps(event,sort_keys=True,separators=(",",":"),ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()
def validate_trace(trace):
    if not trace.get("trace_id") or not trace.get("correlation_id"): return False,"trace and correlation identifiers required"
    if trace.get("trace_end") and trace.get("trace_start") and trace["trace_end"]<trace["trace_start"]: return False,"trace end precedes start"
    count=trace.get("related_record_count",0)
    if not isinstance(count,int) or count<0: return False,"related record count must be nonnegative integer"
    return True,None
def validate_retention_policy(policy):
    days=policy.get("retention_days")
    if not isinstance(days,int) or days<1: return False,"retention must be at least one day"
    if policy.get("archive_required") and not policy.get("archive_reference"): return False,"archive reference required"
    return True,None
