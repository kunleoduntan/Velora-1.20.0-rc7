"""Batch 66: deterministic predictive operational signals from recent metrics."""
from statistics import mean


def forecast_metric(history, *, horizon=3):
    """Simple least-squares projection over numeric observations; no ML dependency."""
    values = [float(v) for v in (history or []) if isinstance(v, (int, float))]
    if len(values) < 2:
        return {"available": False, "reason": "At least two numeric observations are required", "history_count": len(values)}
    xs = list(range(len(values)))
    xbar, ybar = mean(xs), mean(values)
    denom = sum((x - xbar) ** 2 for x in xs)
    slope = sum((x - xbar) * (y - ybar) for x, y in zip(xs, values)) / denom if denom else 0.0
    intercept = ybar - slope * xbar
    projected = [round(intercept + slope * (len(values) - 1 + i), 4) for i in range(1, max(1, int(horizon)) + 1)]
    return {"available": True, "history_count": len(values), "mean": round(ybar, 4), "slope_per_period": round(slope, 4), "forecast": projected, "direction": "Rising" if slope > 0 else "Falling" if slope < 0 else "Stable"}


def build_predictive_signals(metric_history, thresholds=None, *, horizon=3):
    """Forecast configured metrics and flag projected threshold breaches."""
    thresholds = thresholds or {}
    signals = []
    for metric, history in (metric_history or {}).items():
        forecast = forecast_metric(history, horizon=horizon)
        threshold = thresholds.get(metric)
        breach = False
        if forecast.get("available") and threshold is not None:
            breach = any(v >= threshold for v in forecast["forecast"])
        signals.append({"metric": metric, **forecast, "threshold": threshold, "projected_breach": breach,
                       "priority": "High" if breach else "Medium" if forecast.get("direction") == "Rising" else "Low"})
    return {"signals": signals, "projected_breaches": sum(1 for s in signals if s.get("projected_breach"))}
