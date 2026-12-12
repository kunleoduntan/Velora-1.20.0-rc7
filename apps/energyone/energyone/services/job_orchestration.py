"""Batch 37 schedule and retry policy validation helpers; scheduler execution remains runtime integration."""
import json,hashlib
FREQUENCIES={"Hourly","Daily","Weekly","Monthly","Interval","Custom"}
def parse_object(value,label):
    if isinstance(value,dict): return value
    try: obj=json.loads(value or "{}")
    except (TypeError,json.JSONDecodeError) as exc: raise ValueError(f"{label} must be valid JSON") from exc
    if not isinstance(obj,dict): raise ValueError(f"{label} must be a JSON object")
    return obj
def validate_schedule(schedule):
    errors=[]
    if schedule.get("frequency") not in FREQUENCIES: errors.append("invalid frequency")
    if schedule.get("frequency")=="Interval" and int(schedule.get("interval_minutes",0) or 0)<1: errors.append("interval frequency requires interval_minutes >= 1")
    if int(schedule.get("max_concurrent_runs",1) or 0)<1: errors.append("max_concurrent_runs must be >= 1")
    if schedule.get("start_at") and schedule.get("end_at") and schedule["end_at"]<schedule["start_at"]: errors.append("end_at cannot precede start_at")
    if schedule.get("frequency")=="Custom" and not schedule.get("schedule_expression"): errors.append("custom frequency requires schedule expression")
    try: parse_object(schedule.get("retry_policy_json"),"retry_policy_json")
    except ValueError as exc: errors.append(str(exc))
    return not errors,errors
def validate_retry_policy(policy):
    errors=[]
    if int(policy.get("max_attempts",0) or 0)<1: errors.append("max_attempts must be >= 1")
    if int(policy.get("initial_delay_seconds",0) or 0)<0: errors.append("initial delay must be nonnegative")
    if int(policy.get("max_delay_seconds",0) or 0)<int(policy.get("initial_delay_seconds",0) or 0): errors.append("max delay must be >= initial delay")
    try: errors += [] if isinstance(json.loads(policy.get("retryable_errors_json") or "[]"),list) else ["retryable errors must be a list"]
    except json.JSONDecodeError: errors.append("retryable errors must be valid JSON")
    return not errors,errors
def retry_delay(policy,attempt):
    initial=max(0,int(policy.get("initial_delay_seconds",0))); maximum=max(initial,int(policy.get("max_delay_seconds",initial)))
    strategy=policy.get("backoff_strategy","Fixed")
    if strategy=="Linear": delay=initial*max(1,attempt)
    elif strategy=="Exponential": delay=initial*(2**max(0,attempt-1))
    else: delay=initial
    return min(delay,maximum)
def job_idempotency_key(schedule_code,trigger_key):
    return hashlib.sha256(f"{schedule_code}|{trigger_key}".encode()).hexdigest()
