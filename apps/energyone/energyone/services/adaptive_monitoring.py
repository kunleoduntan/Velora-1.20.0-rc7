"""Batch 70: context-aware adaptive monitoring recommendations (non-mutating)."""


def recommend_monitoring_profile(*, base_thresholds=None, context=None, profiles=None, bounds=None):
    """Select a configured context profile and calculate advisory thresholds.

    Profile values may contain threshold_multipliers and sampling_interval_minutes.
    Thresholds are recommendations; this function does not modify monitoring rules.
    """
    base = base_thresholds or {}
    context = context or {}
    profiles = profiles or {}
    bounds = bounds or {}
    profile_key = context.get("profile") or context.get("operating_mode") or "default"
    profile = profiles.get(profile_key, profiles.get("default", {}))
    multipliers = profile.get("threshold_multipliers", {})
    effective = {}
    details = {}
    for metric, threshold in base.items():
        try:
            multiplier = float(multipliers.get(metric, 1.0))
            value = float(threshold) * multiplier
            metric_bounds = bounds.get(metric, {})
            if "min" in metric_bounds: value = max(float(metric_bounds["min"]), value)
            if "max" in metric_bounds: value = min(float(metric_bounds["max"]), value)
            effective[metric] = round(value, 6)
            details[metric] = {"base": threshold, "multiplier": multiplier, "recommended": effective[metric]}
        except (TypeError, ValueError):
            effective[metric] = threshold
            details[metric] = {"base": threshold, "recommended": threshold, "reason": "Non-numeric threshold; unchanged"}
    return {"profile": profile_key, "profile_description": profile.get("description"),
            "recommended_thresholds": effective, "threshold_details": details,
            "sampling_interval_minutes": profile.get("sampling_interval_minutes"),
            "context_factors": context, "change_applied": False,
            "requires_configuration_review": bool(profile.get("requires_review", True))}


def compare_monitoring_profiles(current, recommended):
    current = current or {}
    recommended = recommended or {}
    changes = []
    for metric, value in (recommended.get("recommended_thresholds") or {}).items():
        if current.get(metric) != value:
            changes.append({"metric": metric, "current": current.get(metric), "recommended": value})
    return {"changes": changes, "change_count": len(changes), "automatic_change": False,
            "review_required": bool(changes)}
