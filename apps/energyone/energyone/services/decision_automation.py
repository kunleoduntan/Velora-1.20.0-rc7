"""Batch 69: deterministic operational decision recommendations and action plans.

This service is advisory only. It never executes actions, approvals, notifications,
workflows, or external integrations; those belong to the Velora framework runtime.
"""
from datetime import datetime, timezone


def evaluate_decision_rules(signals, rules=None, *, context=None):
    """Match signals against configuration-driven rules and produce recommendations.

    Rule fields: id, metric (optional), condition (gt/gte/lt/lte/eq/contains),
    threshold/value, action, priority, requires_approval, owner_role, enabled.
    """
    context = context or {}
    rules = [r for r in (rules or []) if r.get("enabled", True)]
    output = []
    for signal in signals or []:
        metric = signal.get("metric") or signal.get("category")
        value = signal.get("value", signal.get("current_value"))
        for rule in rules:
            if rule.get("metric") and rule.get("metric") != metric:
                continue
            condition = rule.get("condition", "gte")
            target = rule.get("threshold", rule.get("value"))
            matched = False
            try:
                if condition == "gt": matched = value > target
                elif condition == "gte": matched = value >= target
                elif condition == "lt": matched = value < target
                elif condition == "lte": matched = value <= target
                elif condition == "eq": matched = value == target
                elif condition == "contains": matched = target in str(value)
            except (TypeError, ValueError):
                matched = False
            if not matched:
                continue
            output.append({
                "rule_id": rule.get("id"), "signal": signal,
                "recommendation": rule.get("action", "Review operational signal"),
                "priority": rule.get("priority", signal.get("priority", "Medium")),
                "requires_approval": bool(rule.get("requires_approval", True)),
                "owner_role": rule.get("owner_role"), "matched_condition": condition,
                "threshold": target, "context": context,
                "decision_status": "Recommendation",
            })
    output.sort(key=lambda x: (0 if x["priority"] == "Critical" else 1 if x["priority"] == "High" else 2, str(x.get("rule_id") or "")))
    return {"recommendations": output, "matched_rules": len(output), "execution_enabled": False,
            "disclaimer": "Recommendations only. Execution and approvals are handled by configured framework services."}


def build_action_plan(recommendations, *, plan_id=None, created_at=None):
    """Convert recommendations to draft action-plan rows without assigning execution."""
    rows = []
    for i, rec in enumerate(recommendations or [], 1):
        rows.append({"plan_id": plan_id, "sequence": i, "source_rule": rec.get("rule_id"),
                    "action": rec.get("recommendation"), "priority": rec.get("priority", "Medium"),
                    "owner_role": rec.get("owner_role"), "requires_approval": rec.get("requires_approval", True),
                    "status": "Proposed", "created_at": created_at or datetime.now(timezone.utc).isoformat(),
                    "execution_state": "Not Executed"})
    return {"plan_id": plan_id, "actions": rows, "action_count": len(rows), "status": "Draft",
            "execution_enabled": False}
