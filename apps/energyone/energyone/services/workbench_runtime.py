"""Batch 42: role-aware workbench resolution and validation helpers."""
ALLOWED_WIDGETS={"Number Card","Chart","Report List","Alert List","Shortcut Group","Activity Feed"}
def validate_workbench_execution(profile, widgets):
    if not profile or not profile.get("active"): return False,"profile is inactive or missing"
    if not isinstance(widgets,list): return False,"widgets must be a list"
    codes=set()
    for w in widgets:
        code=w.get("widget_code")
        if not code or code in codes: return False,"widget codes must be present and unique"
        codes.add(code)
        if w.get("widget_type") not in ALLOWED_WIDGETS: return False,"unsupported widget type"
        width=w.get("layout_width",12)
        if not isinstance(width,int) or not 1<=width<=12: return False,"layout width must be 1-12"
        if w.get("permission_check_required") is not True: return False,"permission check is mandatory"
    refresh=profile.get("refresh_seconds",0)
    if refresh and (not isinstance(refresh,int) or refresh<15): return False,"refresh interval must be at least 15 seconds"
    return True,None
def resolve_role_widgets(widgets, roles):
    role_set=set(roles or [])
    return [w for w in widgets if w.get("enabled",True) and (not w.get("role_reference") or w.get("role_reference") in role_set)]
