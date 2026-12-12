"""Batch 33 dashboard configuration validation and snapshot helpers."""
import json, hashlib
ALLOWED_WIDGET_TYPES={"Number Card","Trend Chart","Bar Chart","Pie Chart","Table","Status Board","Map","Alert List"}
def parse_object(value,label="configuration"):
    if isinstance(value,dict): return value
    try: parsed=json.loads(value or "{}")
    except (TypeError,json.JSONDecodeError) as exc: raise ValueError(f"{label} must be valid JSON") from exc
    if not isinstance(parsed,dict): raise ValueError(f"{label} must be a JSON object")
    return parsed
def validate_widget(widget):
    errors=[]
    if widget.get("widget_type") not in ALLOWED_WIDGET_TYPES: errors.append("unsupported widget_type")
    if widget.get("drilldown_route") and not widget["drilldown_route"].startswith("#/app/"): errors.append("drilldown_route must be an internal app route")
    for key in ("source_fields_json","aggregation_json","filter_json"):
        if widget.get(key):
            try: parse_object(widget[key],key)
            except ValueError as exc: errors.append(str(exc))
    return not errors,errors
def snapshot_checksum(payload):
    if not isinstance(payload,dict): raise ValueError("snapshot payload must be an object")
    raw=json.dumps(payload,sort_keys=True,separators=(",",":"),default=str).encode()
    return hashlib.sha256(raw).hexdigest()
def validate_dashboard(profile):
    errors=[]
    try: layout=parse_object(profile.get("layout_json"),"layout_json")
    except ValueError as exc: errors.append(str(exc)); layout={}
    try: parse_object(profile.get("filters_json"),"filters_json")
    except ValueError as exc: errors.append(str(exc))
    if int(profile.get("refresh_seconds",0) or 0)<0: errors.append("refresh_seconds cannot be negative")
    widgets=layout.get("widgets",[])
    if not isinstance(widgets,list): errors.append("layout.widgets must be a list")
    return not errors,errors
