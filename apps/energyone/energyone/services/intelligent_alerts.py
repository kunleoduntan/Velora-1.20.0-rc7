"""Batch 64: configurable, deduplicated and cooldown-aware alert evaluation."""
from datetime import datetime, timezone
import hashlib
import json

VALID_SEVERITIES = {"Info", "Low", "Medium", "High", "Critical"}
OPS = {"gt": lambda a,b: a>b, "gte": lambda a,b: a>=b, "lt": lambda a,b: a<b, "lte": lambda a,b: a<=b, "eq": lambda a,b: a==b, "ne": lambda a,b: a!=b}


def validate_alert_rule(rule):
    errors=[]
    if not rule.get("name"): errors.append("Rule name is required")
    if rule.get("severity") not in VALID_SEVERITIES: errors.append("Severity must be Info, Low, Medium, High or Critical")
    if rule.get("operator") not in OPS: errors.append("Unsupported comparison operator")
    if not rule.get("metric"): errors.append("Metric is required")
    if rule.get("threshold") is None: errors.append("Threshold is required")
    if rule.get("cooldown_minutes", 0) < 0: errors.append("Cooldown cannot be negative")
    return errors


def evaluate_alert_rules(rules, metrics, *, now=None, prior_alerts=None):
    """Pure evaluator. Does not persist, dispatch, or modify source metrics."""
    current = now or datetime.now(timezone.utc)
    prior = prior_alerts or {}
    output=[]
    for rule in rules or []:
        if rule.get("enabled", True) is False:
            output.append({"rule": rule.get("name"), "state": "Disabled"}); continue
        errors=validate_alert_rule(rule)
        if errors:
            output.append({"rule": rule.get("name"), "state": "Invalid", "errors": errors}); continue
        metric=metrics.get(rule["metric"])
        try:
            triggered = metric is not None and OPS[rule["operator"]](metric, rule["threshold"])
        except TypeError:
            triggered=False
        if not triggered:
            output.append({"rule": rule.get("name"), "state": "Clear", "metric_value": metric}); continue
        fingerprint=hashlib.sha256(json.dumps({"rule": rule.get("name"), "metric": rule["metric"], "operator": rule["operator"], "threshold": rule["threshold"]}, sort_keys=True).encode()).hexdigest()
        previous=prior.get(fingerprint) or {}
        cooldown=int(rule.get("cooldown_minutes", 0))
        last=previous.get("last_triggered_at")
        suppressed=False
        if last and cooldown:
            try:
                last_dt=datetime.fromisoformat(str(last).replace("Z", "+00:00"))
                if last_dt.tzinfo is None: last_dt=last_dt.replace(tzinfo=timezone.utc)
                suppressed=(current-last_dt).total_seconds() < cooldown*60
            except Exception: pass
        output.append({"rule": rule.get("name"), "rule_id": rule.get("name"), "fingerprint": fingerprint,
            "state": "Suppressed" if suppressed else "Triggered", "severity": rule["severity"],
            "metric": rule["metric"], "metric_value": metric, "operator": rule["operator"],
            "threshold": rule["threshold"], "cooldown_minutes": cooldown,
            "suppressed": suppressed, "recommended_action": rule.get("recommended_action") or "Review the metric and configured response."})
    return {"evaluated_at": current.isoformat(), "total_rules": len(rules or []),
            "triggered": sum(1 for a in output if a.get("state") == "Triggered"),
            "suppressed": sum(1 for a in output if a.get("state") == "Suppressed"), "alerts": output}


def build_alert_escalation(alert, policy):
    """Return policy-driven escalation stages; dispatch is delegated to Framework services."""
    if not policy or policy.get("enabled") is False:
        return {"enabled": False, "stages": []}
    stages=[]
    for stage in sorted(policy.get("stages", []), key=lambda s: s.get("after_minutes", 0)):
        if not stage.get("recipient_group") and not stage.get("role"):
            continue
        stages.append({"after_minutes": max(0, int(stage.get("after_minutes", 0))), "recipient_group": stage.get("recipient_group"), "role": stage.get("role"), "notification_channel": stage.get("notification_channel", "Framework Notification")})
    return {"enabled": bool(stages), "alert_fingerprint": alert.get("fingerprint"), "stages": stages}
