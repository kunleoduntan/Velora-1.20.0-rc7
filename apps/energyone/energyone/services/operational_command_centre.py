"""Batch 75: consolidated operational command centre snapshot."""
from .alert_intelligence import rank_alerts, summarize_alerts

DOMAINS = ("production", "maintenance", "hse", "facilities", "integrations", "logistics", "compliance")

def build_command_centre(*, domain_metrics=None, alerts=None, actions=None, predictive=None, executions=None, generated_at=None):
    """Build a read-only command-centre view; source data is not mutated."""
    domain_metrics = domain_metrics or {}
    alerts = rank_alerts(alerts or [])
    actions = actions or []
    predictive = predictive or {}
    executions = executions or []
    domains = {}
    for domain in DOMAINS:
        metrics = dict(domain_metrics.get(domain, {}) or {})
        domains[domain] = {"status": metrics.get("status", "Unknown"), "kpis": metrics.get("kpis", {}),
                           "risk_count": int(metrics.get("risk_count", 0) or 0),
                           "open_items": int(metrics.get("open_items", 0) or 0),
                           "updated_at": metrics.get("updated_at")}
    risk_domains = [d for d, m in domains.items() if m["status"].lower() in {"critical", "warning", "at risk"} or m["risk_count"]]
    execution_counts = {}
    for e in executions:
        status = str((e or {}).get("status", "Unknown"))
        execution_counts[status] = execution_counts.get(status, 0) + 1
    return {"generated_at": generated_at, "domains": domains, "domain_count": len(domains),
            "risk_domains": risk_domains, "alert_summary": summarize_alerts(alerts),
            "top_alerts": alerts[:10], "action_summary": {"total": len(actions),
                "open": sum((a or {}).get("status") not in {"Completed", "Cancelled"} for a in actions),
                "overdue": sum(bool((a or {}).get("overdue")) for a in actions)},
            "predictive_signals": predictive.get("signals", []), "execution_status_counts": execution_counts,
            "sections": ["Cross-domain Status", "Risk Domains", "Alert Priorities", "Management Actions", "Predictive Signals", "Execution Status"]}
