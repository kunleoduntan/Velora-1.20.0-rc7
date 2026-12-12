"""Batch 63: operational runtime analytics and trend summaries."""
from datetime import datetime, timezone


def _date_key(value):
    if not value:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).date().isoformat()
    except Exception:
        return str(value)[:10] if len(str(value)) >= 10 else None


def _count_by(rows, field):
    out = {}
    for row in rows or []:
        value = row.get(field) or "Unknown"
        out[value] = out.get(value, 0) + 1
    return out


def build_operational_analytics(*, automation=None, events=None, devices=None, scheduler=None, now=None):
    """Build deterministic KPI/trend data from injected read-only rows."""
    generated = now or datetime.now(timezone.utc)
    automation, events, devices, scheduler = list(automation or []), list(events or []), list(devices or []), list(scheduler or [])
    automation_status = _count_by(automation, "status")
    event_status = _count_by(events, "status")
    device_status = _count_by(devices, "status")
    scheduler_status = _count_by(scheduler, "status")
    trend = {}
    def add_trend(rows, kind, failure_statuses):
        for row in rows:
            day = _date_key(row.get("created_at") or row.get("started_at") or row.get("modified") or row.get("event_time"))
            if not day:
                continue
            bucket = trend.setdefault(day, {"automation": 0, "automation_failed": 0, "events": 0, "events_failed": 0, "scheduler": 0, "scheduler_failed": 0})
            bucket[kind] += 1
            if row.get("status") in failure_statuses:
                bucket[kind + "_failed"] += 1
    add_trend(automation, "automation", {"Failed", "Dead Letter"})
    add_trend(events, "events", {"Failed", "Dead Letter"})
    add_trend(scheduler, "scheduler", {"Failed", "Blocked"})
    total_auto = len(automation)
    auto_success = sum(1 for row in automation if row.get("status") in {"Completed", "Succeeded", "Success"})
    auto_failure = sum(1 for row in automation if row.get("status") in {"Failed", "Dead Letter"})
    event_total = len(events)
    event_completed = sum(1 for row in events if row.get("status") in {"Completed", "Succeeded", "Processed"})
    event_failed = sum(1 for row in events if row.get("status") in {"Failed", "Dead Letter"})
    return {
        "generated_at": generated.isoformat(),
        "summary": {
            "automation_total": total_auto, "automation_success": auto_success, "automation_failed": auto_failure,
            "automation_success_rate_pct": round((auto_success / total_auto) * 100, 2) if total_auto else None,
            "event_total": event_total, "event_completed": event_completed, "event_failed": event_failed,
            "event_processing_rate_pct": round((event_completed / event_total) * 100, 2) if event_total else None,
            "device_total": len(devices), "device_attention": sum(1 for d in devices if d.get("health") in {"Warning", "Critical"}),
            "scheduler_total": len(scheduler), "scheduler_failed": scheduler_status.get("Failed", 0) + scheduler_status.get("Blocked", 0),
        },
        "status_breakdown": {"automation": automation_status, "events": event_status, "devices": device_status, "scheduler": scheduler_status},
        "daily_trend": [{"date": day, **values} for day, values in sorted(trend.items())],
    }
