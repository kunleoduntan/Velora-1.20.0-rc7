"""Batch 32 deterministic rule validation and idempotency utilities."""
import json, hashlib

def parse_config(value, label="config"):
    if isinstance(value, dict): return value
    try: parsed=json.loads(value or "{}")
    except (TypeError, json.JSONDecodeError) as exc: raise ValueError(f"{label} must be valid JSON") from exc
    if not isinstance(parsed, dict): raise ValueError(f"{label} must be a JSON object")
    return parsed

def rule_idempotency_key(rule_name, trigger_type, trigger_key):
    return hashlib.sha256(f"{rule_name}|{trigger_type}|{trigger_key}".encode()).hexdigest()

def validate_rule(rule):
    errors=[]
    if not rule.get("rule_name"): errors.append("rule_name is required")
    if not rule.get("actions"): errors.append("at least one action is required")
    if rule.get("cooldown_minutes",0) < 0: errors.append("cooldown_minutes cannot be negative")
    if rule.get("max_attempts",1) < 1: errors.append("max_attempts must be >= 1")
    if "Invoke Framework Workflow" in rule.get("actions",[]) and not rule.get("framework_workflow"): errors.append("Framework workflow reference is required")
    return not errors, errors

def matches_conditions(data, conditions):
    """Small allowlisted condition evaluator; no arbitrary Python execution."""
    for field, expected in conditions.items():
        if isinstance(expected, dict):
            op=expected.get("operator", "eq"); val=expected.get("value")
            actual=data.get(field)
            checks={"eq":lambda: actual==val,"ne":lambda: actual!=val,"gt":lambda: actual is not None and actual>val,"gte":lambda: actual is not None and actual>=val,"lt":lambda: actual is not None and actual<val,"lte":lambda: actual is not None and actual<=val,"in":lambda: actual in val,"contains":lambda: val in actual if actual is not None else False}
            if op not in checks: return False
            if not checks[op](): return False
        elif data.get(field)!=expected: return False
    return True
