"""Batch 77: enterprise operational performance optimization and release closeout."""

def compare_periods(current, previous, *, metric_directions=None):
    """Compare KPI dictionaries, respecting declared higher/lower-is-better direction."""
    current=current or {}; previous=previous or {}; directions=metric_directions or {}; out={}
    for key in sorted(set(current)|set(previous)):
        c,p=current.get(key),previous.get(key)
        if not isinstance(c,(int,float)) or not isinstance(p,(int,float)):
            out[key]={"current":c,"previous":p,"change":None,"change_percent":None,"trend":"Uncomparable"}; continue
        delta=round(c-p,6); pct=round(delta/abs(p)*100,2) if p else None
        direction=directions.get(key,"higher_is_better")
        improved=(delta>0 if direction=="higher_is_better" else delta<0 if direction=="lower_is_better" else None)
        trend="Improved" if improved is True else "Declined" if improved is False else "Changed"
        out[key]={"current":c,"previous":p,"change":delta,"change_percent":pct,"trend":trend,"direction":direction}
    return out

def optimization_opportunities(*, metrics=None, benchmarks=None, metric_directions=None):
    """Identify performance gaps; never make configuration or operational changes."""
    metrics=metrics or {}; benchmarks=benchmarks or {}; directions=metric_directions or {}; results=[]
    for key,value in metrics.items():
        target=benchmarks.get(key)
        if not isinstance(value,(int,float)) or not isinstance(target,(int,float)): continue
        direction=directions.get(key,"higher_is_better")
        gap=round(target-value,6) if direction=="higher_is_better" else round(value-target,6)
        if gap>0:
            results.append({"metric":key,"actual":value,"benchmark":target,"gap":gap,"direction":direction,
                           "opportunity_score":round(abs(gap)/(abs(target) or 1)*100,2),"status":"Opportunity Identified",
                           "recommendation":"Review improvement options and create a governed action plan.","execution_enabled":False})
    results.sort(key=lambda x:(-x["opportunity_score"],x["metric"]))
    return results

def build_enterprise_performance_summary(*, current=None, previous=None, benchmarks=None, directions=None, risk_count=0, action_count=0):
    comparisons=compare_periods(current,previous,metric_directions=directions)
    opportunities=optimization_opportunities(metrics=current,benchmarks=benchmarks,metric_directions=directions)
    return {"comparisons":comparisons,"opportunities":opportunities,"improved_metrics":sum(v.get("trend")=="Improved" for v in comparisons.values()),
            "declined_metrics":sum(v.get("trend")=="Declined" for v in comparisons.values()),"opportunity_count":len(opportunities),
            "risk_count":max(0,int(risk_count or 0)),"action_count":max(0,int(action_count or 0)),
            "summary":"Performance comparison and opportunity analysis complete.","configuration_mutations":False,"execution_enabled":False}
