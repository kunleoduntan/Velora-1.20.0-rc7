"""Batch 57: configuration validation and safe preview for operational automation."""
from copy import deepcopy
from .automation_runtime import ALLOWED_ACTIONS, ALLOWED_OPERATORS, evaluate_condition, validate_rule

ACTION_REQUIRED = {
    "Create Operational Exception": ("exception_type",),
    "Create Follow-up Record": ("assignment_type",),
    "Create Notification": ("message_template",),
    "Invoke Framework Workflow": ("workflow_name",),
}


def validate_automation_configuration(rule, action_config=None):
    """Validate rule and action configuration without executing side effects."""
    action_config = action_config or rule.get("action_config") or {}
    ok, errors = validate_rule(rule)
    errors = list(errors)
    action = rule.get("action_type")
    if action not in ALLOWED_ACTIONS:
        errors.append("action type is not supported")
    else:
        for field in ACTION_REQUIRED[action]:
            if not action_config.get(field):
                errors.append(f"{action}: {field} is required")
    if rule.get("condition"):
        try:
            evaluate_condition(rule["condition"], {})
        except (TypeError, ValueError, KeyError) as exc:
            errors.append(f"condition invalid: {exc}")
    if rule.get("idempotency_strategy") == "Custom Key" and not rule.get("custom_key_expression"):
        errors.append("custom idempotency key expression required")
    if rule.get("max_attempts", 3) > 20:
        errors.append("max attempts cannot exceed 20")
    return {"valid": bool(ok and not errors), "errors": errors, "action_config": deepcopy(action_config)}


def preview_automation(rule, sample_event, action_config=None):
    """Dry-run matching and action description; never invokes a handler."""
    validation = validate_automation_configuration(rule, action_config)
    if not validation["valid"]:
        return {"status": "Invalid Configuration", "errors": validation["errors"], "would_execute": False}
    if not rule.get("enabled", True):
        return {"status": "Disabled", "would_execute": False}
    if rule.get("trigger_event") != sample_event.get("event_type"):
        return {"status": "Trigger Mismatch", "would_execute": False}
    trigger_doctype = rule.get("trigger_doctype")
    source_doctype = sample_event.get("source_doctype")
    if trigger_doctype and source_doctype and trigger_doctype != source_doctype:
        return {"status": "Document Type Mismatch", "would_execute": False}
    try:
        matches = evaluate_condition(rule.get("condition") or {}, sample_event.get("payload") or {})
    except Exception as exc:
        return {"status": "Condition Error", "errors": [str(exc)], "would_execute": False}
    return {"status": "Would Execute" if matches else "Condition Not Met", "would_execute": bool(matches),
            "rule": rule.get("name") or rule.get("rule_id"), "action_type": rule.get("action_type"),
            "action_config": validation["action_config"], "sample_event_key": sample_event.get("event_key") or sample_event.get("event_id")}


def configuration_catalogue():
    return {"actions": sorted(ALLOWED_ACTIONS), "operators": sorted(ALLOWED_OPERATORS),
            "required_action_fields": {k: list(v) for k, v in ACTION_REQUIRED.items()},
            "condition_schema": {"all": "array of conditions", "any": "array of conditions",
                                "condition": {"field": "payload field", "operator": sorted(ALLOWED_OPERATORS), "value": "expected value"}}}
