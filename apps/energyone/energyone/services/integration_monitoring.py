"""Pure helpers for integration monitoring and bounded retry controls."""
from datetime import datetime, timezone
import hashlib, json

def retry_delay(attempt, strategy="Exponential", base_seconds=30, maximum_seconds=3600):
    if not isinstance(attempt,int) or attempt < 1: raise ValueError("attempt must be >= 1")
    if base_seconds < 0 or maximum_seconds < 0: raise ValueError("delay bounds must be non-negative")
    if strategy == "Fixed": delay=base_seconds
    elif strategy == "Linear": delay=base_seconds*attempt
    elif strategy == "Exponential": delay=base_seconds*(2**(attempt-1))
    else: raise ValueError("unsupported retry strategy")
    return min(delay,maximum_seconds)

def validate_retry_item(item):
    errors=[]
    for key in ("integration_reference","idempotency_key"):
        if not item.get(key): errors.append(f"{key} is required")
    attempts=item.get("attempt_count",0); maximum=item.get("maximum_attempts",0)
    if not isinstance(attempts,int) or attempts<0: errors.append("attempt_count must be non-negative integer")
    if not isinstance(maximum,int) or maximum<1: errors.append("maximum_attempts must be >= 1")
    status=item.get("retry_status")
    if status not in {"Pending","Retrying","Succeeded","Dead Letter","Cancelled"}: errors.append("invalid retry_status")
    if status=="Dead Letter" and attempts<maximum: errors.append("dead-letter requires attempts >= maximum")
    return not errors,errors

def validate_circuit_breaker(item):
    errors=[]
    if item.get("breaker_state") not in {"Closed","Open","Half Open"}: errors.append("invalid breaker_state")
    for key in ("failure_threshold","success_threshold","open_duration_seconds"):
        value=item.get(key)
        if not isinstance(value,int) or value<1: errors.append(f"{key} must be >= 1")
    for key in ("consecutive_failures","consecutive_successes"):
        value=item.get(key,0)
        if not isinstance(value,int) or value<0: errors.append(f"{key} must be non-negative")
    if item.get("operator_override") and not item.get("override_reason"): errors.append("override_reason required for override")
    return not errors,errors

def health_status(latency_ms, failures, degraded_latency_ms=1000, unavailable_failures=3):
    if failures>=unavailable_failures: return "Unavailable"
    if failures>0 or latency_ms is None or latency_ms>=degraded_latency_ms: return "Degraded"
    return "Healthy"

def retry_idempotency_key(integration,source):
    if not integration or not source: raise ValueError("integration and source are required")
    return hashlib.sha256(f"{integration}|{source}".encode()).hexdigest()
