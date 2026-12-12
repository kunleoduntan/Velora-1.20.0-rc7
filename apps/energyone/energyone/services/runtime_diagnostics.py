"""Batch 62: adapter-driven runtime diagnostics with safe, actionable findings."""
from datetime import datetime, timezone

CRITICAL = {"Unavailable", "Failed", "Critical"}
WARNING = {"Warning", "Degraded", "Not Configured", "Unknown"}


def build_runtime_diagnostics(*, checks=None, generated_at=None):
    """Normalize injected checks; this service performs no probes or side effects."""
    now = generated_at or datetime.now(timezone.utc)
    normalized = []
    for item in checks or []:
        row = dict(item)
        status = str(row.get("status") or "Unknown")
        row["status"] = status
        row.setdefault("check_name", "Unnamed check")
        row.setdefault("detail", "No detail provided")
        row.setdefault("recommendation", "Review this check and its runtime adapter configuration.")
        normalized.append(row)
    critical = sum(1 for row in normalized if row["status"] in CRITICAL)
    warning = sum(1 for row in normalized if row["status"] in WARNING)
    if critical:
        overall = "Critical"
    elif warning:
        overall = "Warning"
    elif normalized and all(row["status"] in {"Ready", "Connected", "Healthy", "Passed"} for row in normalized):
        overall = "Healthy"
    else:
        overall = "Unknown"
    return {"generated_at": now.isoformat(), "status": overall,
            "summary": {"total": len(normalized), "critical": critical, "warning": warning,
                       "healthy": sum(1 for row in normalized if row["status"] in {"Ready", "Connected", "Healthy", "Passed"})},
            "checks": normalized}


def default_runtime_checks(adapter_status=None):
    """Build conservative adapter checks; missing adapters are not assumed healthy."""
    status = adapter_status or {}
    checks = []
    for name, value in sorted(status.items()):
        text = str(value)
        level = "Ready" if text in {"Ready", "Connected"} else "Warning" if text.startswith("Warning") else "Unavailable"
        checks.append({"check_name": name.replace("_", " ").title(), "status": level,
                       "detail": text, "recommendation": "Inspect the adapter initialization output and required Framework APIs."})
    if not checks:
        checks.append({"check_name": "Runtime adapter initialization", "status": "Unknown",
                      "detail": "No adapter status was supplied.",
                      "recommendation": "Initialize the Framework runtime adapters and rerun diagnostics."})
    return build_runtime_diagnostics(checks=checks)
