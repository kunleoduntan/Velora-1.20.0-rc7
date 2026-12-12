"""Batch 58: unified runtime operations centre snapshot from injected sources."""
from datetime import datetime, timezone


def _rows(source, **filters):
    if source is None:
        return []
    if callable(source):
        try:
            result = source(**filters)
        except TypeError:
            result = source()
    elif isinstance(source, (list, tuple)):
        result = source
    else:
        result = []
    return list(result or [])


def build_operations_snapshot(*, scheduler=None, automation=None, events=None, devices=None, now=None):
    """Read-only normalized summary. Sources can be adapter callables or row collections."""
    current = now or datetime.now(timezone.utc)
    jobs = _rows(scheduler, now=current)
    executions = _rows(automation, now=current)
    queue = _rows(events, now=current)
    device_rows = _rows(devices, now=current)
    counts = lambda rows, field: {status: sum(1 for r in rows if r.get(field) == status)
                                 for status in sorted({r.get(field) for r in rows if r.get(field)})}
    event_status = counts(queue, "status")
    automation_status = counts(executions, "status")
    scheduler_status = counts(jobs, "status")
    return {
        "generated_at": current.isoformat(),
        "scheduler": {"total": len(jobs), "by_status": scheduler_status,
                     "failed": scheduler_status.get("Failed", 0), "running": scheduler_status.get("Running", 0)},
        "automation": {"total": len(executions), "by_status": automation_status,
                      "failed": automation_status.get("Failed", 0), "running": automation_status.get("Running", 0),
                      "retrying": automation_status.get("Retrying", 0)},
        "integration_events": {"total": len(queue), "by_status": event_status,
                              "pending": event_status.get("Pending", 0), "retrying": event_status.get("Retrying", 0),
                              "dead_letter": event_status.get("Dead Letter", 0), "failed": event_status.get("Failed", 0)},
        "devices": {"total": len(device_rows), "active": sum(1 for d in device_rows if d.get("status") == "Active"),
                    "suspended": sum(1 for d in device_rows if d.get("status") == "Suspended"),
                    "revoked": sum(1 for d in device_rows if d.get("status") == "Revoked"),
                    "attention": sum(1 for d in device_rows if d.get("health") in {"Warning", "Critical"})},
        "attention_items": [
            {"area": "Scheduler", "reference": r.get("name") or r.get("job_name"), "status": r.get("status"), "detail": r.get("error")}
            for r in jobs if r.get("status") in {"Failed", "Blocked"}
        ] + [
            {"area": "Automation", "reference": r.get("name") or r.get("execution_id"), "status": r.get("status"), "detail": r.get("error")}
            for r in executions if r.get("status") in {"Failed", "Retrying"}
        ] + [
            {"area": "Integration Event", "reference": r.get("event_key") or r.get("name"), "status": r.get("status"), "detail": r.get("last_error")}
            for r in queue if r.get("status") in {"Failed", "Retrying", "Dead Letter"}
        ] + [
            {"area": "Device", "reference": d.get("name") or d.get("device_id"), "status": d.get("status"), "detail": d.get("health")}
            for d in device_rows if d.get("health") in {"Warning", "Critical"}
        ]
    }


def operations_centre_health(snapshot):
    attention = snapshot.get("attention_items", [])
    dead = snapshot.get("integration_events", {}).get("dead_letter", 0)
    failed = sum(snapshot.get(area, {}).get("failed", 0) for area in ("scheduler", "automation", "integration_events"))
    if dead or failed or any(i.get("status") == "Critical" for i in attention):
        level = "Critical"
    elif attention or snapshot.get("devices", {}).get("attention", 0):
        level = "Warning"
    else:
        level = "Healthy"
    return {"status": level, "attention_count": len(attention), "dead_letter_count": dead, "failed_count": failed}
