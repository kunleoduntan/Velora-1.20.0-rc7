import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from energyone.services.execution_integration import execution_request, validate_execution_result
from energyone.services.action_lifecycle import transition_action, lifecycle_monitor
from energyone.services.closed_loop_operations import evaluate_closed_loop, closed_loop_summary

def test_execution_requires_explicit_enable_and_approval():
    base={"action_id":"A1","operation":"shutdown","target":"P-1","approval_required":True,"approval_state":"Pending","execution_enabled":True}
    blocked=execution_request(base); assert not blocked["valid"] and blocked["status"] == "Blocked"
    base["approval_state"]="Approved"; ready=execution_request(base); assert ready["valid"] and ready["safe_default"] == "Not Executed"
    assert validate_execution_result(ready,{"status":"Succeeded"})["valid"]

def test_execution_request_idempotency_and_completed_action_guard():
    a={"action_id":"A2","operation":"inspect","execution_enabled":True,"approval_required":False}
    r1=execution_request(a); r2=execution_request(a); assert r1["request_key"] == r2["request_key"]
    a["status"]="Completed"; assert not execution_request(a)["valid"]

def test_lifecycle_transition_and_evidence_guard():
    a={"action_id":"A3","status":"In Progress","approval_required":False,"completion_evidence_required":True}
    assert not transition_action(a,"Completed")["valid"]
    a["completion_evidence"]="proof"; result=transition_action(a,"Completed",today="2026-11-30")
    assert result["valid"] and result["action"]["completed_at"] == "2026-11-30"

def test_lifecycle_monitor_overdue_unassigned():
    result=lifecycle_monitor([{"action_id":"A4","due_date":"2026-11-01","status":"Open"}],today="2026-11-30")
    assert result["overdue_count"] == 1 and result["unassigned_count"] == 1

def test_closed_loop_followup_is_draft_only():
    action={"action_id":"A5","title":"Reduce downtime","baseline_value":10,"target_value":5,"outcome_value":8,"status":"Completed"}
    result=evaluate_closed_loop(action, verification={"verified": True}); assert result["available"] and result["follow_up"]["execution_enabled"] is False

def test_closed_loop_summary_counts_effectiveness():
    actions=[{"action_id":"A6","baseline_value":10,"target_value":5,"outcome_value":4},{"action_id":"A7","baseline_value":10,"target_value":5,"outcome_value":12}]
    summary=closed_loop_summary(actions); assert summary["effective"] == 1 and summary["not_effective"] == 1
