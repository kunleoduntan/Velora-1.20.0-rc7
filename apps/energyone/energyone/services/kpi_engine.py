"""Batch 31 safe operational KPI calculation primitives."""
from statistics import mean

def calculate_kpi(method, values, numerator=None, denominator=None, weights=None):
    vals=[float(v) for v in values if v is not None]
    if method == "Count": return float(len(values))
    if method == "Sum": return sum(vals)
    if method == "Average": return mean(vals) if vals else 0.0
    if method == "Ratio": return float(numerator or 0)/float(denominator) if denominator not in (None,0) else None
    if method == "Rate": return float(numerator or 0)/float(denominator) if denominator not in (None,0) else None
    if method == "Weighted Average":
        pairs=list(zip(vals, weights or [])); total=sum(w for _,w in pairs)
        return sum(v*w for v,w in pairs)/total if total else None
    if method == "Duration": return sum(vals)
    raise ValueError(f"Unsupported KPI calculation method: {method}")

def evaluate_performance(actual, target, warning=None, critical=None, higher_is_better=True):
    if actual is None or target is None: return "Not Evaluated", None, None
    variance=float(actual)-float(target)
    variance_pct=(variance/abs(float(target))*100) if target not in (0,None) else None
    score=actual if higher_is_better else -actual
    target_score=target if higher_is_better else -target
    if critical is not None and ((score < critical) if higher_is_better else (actual > critical)): status="Critical"
    elif warning is not None and ((score < warning) if higher_is_better else (actual > warning)): status="Warning"
    else: status="On Target"
    return status, variance, variance_pct
