"""Batch 71: management action tracking and outcome effectiveness evaluation."""
from datetime import datetime, timezone

VALID_STATUSES = {"Proposed", "Open", "In Progress", "On Hold", "Completed", "Cancelled"}


def normalize_management_action(action):
    row = dict(action or {})
    status = row.get("status", "Proposed")
    if status not in VALID_STATUSES:
        status = "Proposed"
    return {"action_id": row.get("action_id"), "title": row.get("title") or row.get("action") or "Untitled action",
            "description": row.get("description"), "source": row.get("source"),
            "owner": row.get("owner"), "owner_role": row.get("owner_role"),
            "priority": row.get("priority", "Medium"), "due_date": row.get("due_date"),
            "status": status, "approval_required": bool(row.get("approval_required", True)),
            "approval_state": row.get("approval_state", "Pending" if row.get("approval_required", True) else "Not Required"),
            "created_at": row.get("created_at") or datetime.now(timezone.utc).isoformat(),
            "completed_at": row.get("completed_at"), "baseline_value": row.get("baseline_value"),
            "target_value": row.get("target_value"), "outcome_value": row.get("outcome_value"),
            "notes": row.get("notes")}


def summarize_management_actions(actions, *, today=None):
    today = today or datetime.utcnow().date().isoformat()
    rows = [normalize_management_action(a) for a in (actions or [])]
    overdue = [a for a in rows if a.get("due_date") and a["due_date"] < today and a["status"] not in {"Completed", "Cancelled"}]
    return {"total": len(rows), "open": sum(a["status"] in {"Proposed", "Open", "In Progress", "On Hold"} for a in rows),
            "in_progress": sum(a["status"] == "In Progress" for a in rows),
            "completed": sum(a["status"] == "Completed" for a in rows),
            "cancelled": sum(a["status"] == "Cancelled" for a in rows),
            "overdue": len(overdue), "overdue_actions": overdue,
            "awaiting_approval": sum(a["approval_state"] == "Pending" for a in rows)}


def evaluate_action_effectiveness(action, *, direction="lower_is_better"):
    """Evaluate measured outcome against baseline and target, if numeric values exist."""
    row = normalize_management_action(action)
    baseline, target, outcome = row.get("baseline_value"), row.get("target_value"), row.get("outcome_value")
    if not all(isinstance(v, (int, float)) for v in (baseline, target, outcome)):
        return {"available": False, "action_id": row.get("action_id"), "reason": "Numeric baseline, target and outcome are required"}
    improved = outcome < baseline if direction == "lower_is_better" else outcome > baseline
    target_met = outcome <= target if direction == "lower_is_better" else outcome >= target
    delta = outcome - baseline
    improvement_pct = (abs(delta) / abs(baseline) * 100) if baseline else None
    return {"available": True, "action_id": row.get("action_id"), "baseline": baseline, "target": target,
            "outcome": outcome, "direction": direction, "improved": improved, "target_met": target_met,
            "delta": round(delta, 6), "improvement_percent": round(improvement_pct, 2) if improvement_pct is not None else None,
            "effectiveness": "Effective" if target_met else "Partially Effective" if improved else "Not Effective"}
