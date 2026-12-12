"""Batch 67: alert clustering, prioritization and actionable summaries."""
SEVERITY_WEIGHT = {"Critical": 100, "High": 75, "Medium": 50, "Low": 25, "Info": 10}


def rank_alerts(alerts, *, operational_context=None):
    context = operational_context or {}
    ranked = []
    for alert in alerts or []:
        severity = alert.get("severity", "Info")
        score = SEVERITY_WEIGHT.get(severity, 10)
        if alert.get("suppressed") or alert.get("state") == "Suppressed": score -= 15
        if alert.get("asset_id") in (context.get("critical_assets") or []): score += 20
        if alert.get("overdue") or alert.get("age_minutes", 0) > context.get("aging_threshold_minutes", 60): score += 10
        ranked.append({**alert, "priority_score": max(0, score), "priority_band": "Urgent" if score >= 90 else "High" if score >= 70 else "Normal" if score >= 40 else "Low"})
    ranked.sort(key=lambda a: (-a["priority_score"], str(a.get("created_at") or ""), str(a.get("rule") or "")))
    return ranked


def summarize_alerts(alerts):
    rows = list(alerts or [])
    return {"total": len(rows), "critical": sum(a.get("severity") == "Critical" for a in rows),
            "high": sum(a.get("severity") == "High" for a in rows),
            "suppressed": sum(a.get("state") == "Suppressed" or a.get("suppressed") is True for a in rows),
            "urgent": sum(a.get("priority_band") == "Urgent" for a in rows),
            "top_actions": [a.get("recommended_action") for a in rows if a.get("recommended_action")][:5]}
