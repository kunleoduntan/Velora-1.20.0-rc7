"""Batch 68: executive operational snapshot and decision-oriented dashboard payload."""
from .alert_intelligence import rank_alerts, summarize_alerts


def build_executive_operational_dashboard(*, analytics=None, alerts=None, predictive=None, maintenance=None, sync=None):
    analytics = analytics or {}
    summary = analytics.get("summary", {})
    ranked = rank_alerts(alerts or [])
    prediction = predictive or {}
    maintenance = maintenance or {}
    sync = sync or {}
    risks = []
    if summary.get("automation_failed", 0): risks.append({"category": "Automation", "count": summary["automation_failed"], "action": "Review failed automation executions"})
    if summary.get("event_failed", 0): risks.append({"category": "Integration", "count": summary["event_failed"], "action": "Investigate failed integration events"})
    if summary.get("device_attention", 0): risks.append({"category": "Devices", "count": summary["device_attention"], "action": "Inspect devices reporting warning or critical health"})
    if maintenance.get("overdue", 0): risks.append({"category": "Maintenance", "count": maintenance["overdue"], "action": "Prioritize overdue maintenance"})
    if sync.get("lagging", 0): risks.append({"category": "Synchronization", "count": sync["lagging"], "action": "Resolve synchronization lag"})
    for signal in prediction.get("signals", []):
        if signal.get("projected_breach"):
            risks.append({"category": "Forecast", "metric": signal.get("metric"), "action": f"Address projected threshold breach for {signal.get('metric')}"})
    return {"kpis": summary, "alert_summary": summarize_alerts(ranked), "prioritized_alerts": ranked[:10],
            "predictive_signals": prediction.get("signals", []), "risks_and_actions": risks,
            "generated_sections": ["Operational KPIs", "Alert Priorities", "Predictive Signals", "Risks and Actions"]}
