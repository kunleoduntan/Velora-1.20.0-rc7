"""Batch 65: operational performance metrics and diagnostics summaries."""
from datetime import datetime, timezone


def build_operational_performance(*, automation=None, events=None, devices=None, scheduler=None, now=None):
    current=now or datetime.now(timezone.utc)
    auto=list(automation or []); evt=list(events or []); dev=list(devices or []); jobs=list(scheduler or [])
    def avg(values):
        values=[v for v in values if isinstance(v, (int, float)) and v >= 0]
        return round(sum(values)/len(values), 2) if values else None
    automation_durations=[r.get("duration_seconds") for r in auto]
    event_durations=[r.get("processing_seconds") for r in evt]
    sync_lag=[r.get("sync_lag_seconds") for r in dev]
    return {"generated_at":current.isoformat(), "metrics":{
        "automation_execution_count":len(auto), "automation_success_rate_pct":round(sum(1 for r in auto if r.get("status") in {"Completed","Succeeded","Success"})/len(auto)*100,2) if auto else None,
        "automation_avg_duration_seconds":avg(automation_durations), "automation_max_duration_seconds":max(automation_durations) if automation_durations else None,
        "event_count":len(evt), "event_completion_rate_pct":round(sum(1 for r in evt if r.get("status") in {"Completed","Succeeded","Processed"})/len(evt)*100,2) if evt else None,
        "event_avg_processing_seconds":avg(event_durations), "event_max_processing_seconds":max(event_durations) if event_durations else None,
        "device_sync_lag_avg_seconds":avg(sync_lag), "device_sync_lag_max_seconds":max(sync_lag) if sync_lag else None,
        "device_attention_count":sum(1 for r in dev if r.get("health") in {"Warning","Critical"}),
        "scheduler_job_count":len(jobs), "scheduler_failure_count":sum(1 for r in jobs if r.get("status") in {"Failed","Blocked"}),
    }, "coverage":{"automation_duration_samples":len([v for v in automation_durations if isinstance(v,(int,float))]), "event_duration_samples":len([v for v in event_durations if isinstance(v,(int,float))]), "device_sync_samples":len([v for v in sync_lag if isinstance(v,(int,float))])}}
