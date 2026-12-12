from velora import Document, throw
import json
def validate_rule_config(condition_json, action_json, action_type, cooldown, attempts, strategy, custom_key, workflow_ref):
    try: conditions = json.loads(condition_json or "{}")
    except (TypeError, ValueError): throw("Condition JSON must be valid JSON.")
    if not isinstance(conditions, dict): throw("Condition JSON must be an object.")
    try: actions = json.loads(action_json or "{}")
    except (TypeError, ValueError): throw("Action configuration must be valid JSON.")
    if not isinstance(actions, dict): throw("Action configuration must be a JSON object.")
    if action_type == "Invoke Framework Workflow" and not (workflow_ref or actions.get("workflow_reference")): throw("Framework workflow action requires a configured workflow reference.")
    if strategy == "Custom Key" and not (custom_key or actions.get("idempotency_key")): throw("Custom key strategy requires an idempotency key expression.")
    if cooldown is not None and cooldown < 0: throw("Cooldown minutes cannot be negative.")
    if attempts is not None and attempts < 1: throw("Maximum attempts must be at least one.")
    return conditions, actions
class OperationalAutomationRule(Document):
 def validate(self):
  validate_rule_config(self.condition_json, self.action_config_json, self.action_type, self.cooldown_minutes, self.max_attempts, self.idempotency_strategy, self.custom_key_expression, self.framework_workflow_reference)
