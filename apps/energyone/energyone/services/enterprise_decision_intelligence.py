"""Batch 76: cross-domain decision intelligence and ranked decision briefs."""
from .alert_intelligence import rank_alerts

DOMAIN_WEIGHTS = {"hse": 1.35, "production": 1.2, "maintenance": 1.15, "facilities": 1.0,
                  "integrations": 0.95, "compliance": 1.25, "logistics": 0.9}

def _severity_score(severity):
    return {"critical": 100, "high": 75, "medium": 50, "low": 25, "info": 10}.get(str(severity or "medium").lower(), 50)

def rank_enterprise_decisions(signals, *, max_items=20):
    """Rank signals deterministically; decision items are advisory and draft-only."""
    rows=[]
    for signal in signals or []:
        s=dict(signal or {})
        domain=str(s.get("domain", "other")).lower()
        impact=max(0.0, float(s.get("impact", 1) or 0))
        urgency=max(0.0, min(1.0, float(s.get("urgency", 0.5) or 0)))
        confidence=max(0.0, min(1.0, float(s.get("confidence", 0.75) or 0)))
        score=round(_severity_score(s.get("severity"))*DOMAIN_WEIGHTS.get(domain, 0.85)*impact*urgency*confidence, 2)
        s.update({"domain": domain, "decision_score": score, "priority_band": "Urgent" if score >= 90 else "High" if score >= 55 else "Normal" if score >= 25 else "Low",
                 "decision_status": "Draft Recommendation", "requires_authorization": bool(s.get("requires_authorization", True)),
                 "execution_enabled": False})
        rows.append(s)
    rows.sort(key=lambda x: (-x["decision_score"], str(x.get("signal_id", x.get("title", "")))))
    return rows[:max(0, int(max_items))]

def build_decision_brief(*, signals=None, alerts=None, domain_status=None, action_backlog=None, max_items=10):
    ranked=rank_enterprise_decisions(signals, max_items=max_items)
    alert_rows=rank_alerts(alerts or [])
    status=domain_status or {}
    backlog=action_backlog or {}
    return {"decisions": ranked, "decision_count": len(ranked), "top_decision": ranked[0] if ranked else None,
            "alert_count": len(alert_rows), "critical_alerts": sum(str(a.get("severity", "")).lower()=="critical" for a in alert_rows),
            "domain_status": status, "action_backlog": backlog,
            "recommendation": "Review and authorize priority decisions through the configured workflow." if ranked else "No decision signals available.",
            "execution_enabled": False}
