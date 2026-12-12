"""Batch 35 deployment readiness and security checklist evaluation."""
REQUIRED_CATEGORIES={"Configuration","Permissions","Security","Integration","Data","Scheduler","Backup","Monitoring","Testing"}
def evaluate_readiness(checks):
    rows=list(checks); blockers=[]; warnings=[]; missing=[]
    seen=set()
    for c in rows:
        cat=c.get("check_category"); seen.add(cat)
        status=c.get("status","Not Checked")
        if status=="Fail" and c.get("blocking"): blockers.append(c.get("check_code") or c.get("check_name") or cat)
        elif status in ("Fail","Warning","Not Checked"): warnings.append(c.get("check_code") or c.get("check_name") or cat)
    missing=sorted(REQUIRED_CATEGORIES-seen)
    if missing: warnings.extend(["Missing category: "+x for x in missing])
    return {"ready":not blockers and not missing,"blocking_failures":blockers,"warnings":warnings,"missing_categories":missing}
def validate_feature_flags(value):
    if not isinstance(value,dict): return False,"feature flags must be an object"
    if any(not isinstance(v,bool) for v in value.values()): return False,"feature flag values must be boolean"
    return True,None
def validate_security_findings(findings):
    if not isinstance(findings,list): return False,"findings must be a list"
    allowed={"Low","Moderate","High","Critical"}
    for item in findings:
        if not isinstance(item,dict) or item.get("severity") not in allowed: return False,"each finding requires a valid severity"
        if not item.get("finding"): return False,"each finding requires finding text"
    return True,None
