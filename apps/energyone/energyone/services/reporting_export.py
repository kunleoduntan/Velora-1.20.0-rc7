"""Batch 38 report catalogue and request validation helpers."""
import json
ALLOWED_FORMATS={"Excel","PDF","JSON"}
def parse_object(value,label):
    if isinstance(value,dict): return value
    try: obj=json.loads(value or "{}")
    except (TypeError,json.JSONDecodeError) as exc: raise ValueError(f"{label} must be valid JSON") from exc
    if not isinstance(obj,dict): raise ValueError(f"{label} must be a JSON object")
    return obj
def validate_catalogue(item):
    errors=[]
    if not item.get("report_code"): errors.append("report_code required")
    if not item.get("report_reference"): errors.append("report_reference required")
    try: formats=json.loads(item.get("formats_json") or "[]")
    except json.JSONDecodeError: formats=None
    if not isinstance(formats,list): errors.append("formats_json must be a list")
    elif not formats or any(f not in ALLOWED_FORMATS for f in formats): errors.append("formats list must contain supported formats")
    try: parse_object(item.get("parameter_schema_json"),"parameter_schema_json")
    except ValueError as exc: errors.append(str(exc))
    return not errors,errors
def validate_request(request):
    errors=[]
    if request.get("output_format") not in ALLOWED_FORMATS: errors.append("unsupported output format")
    if not request.get("catalogue"): errors.append("catalogue reference required")
    if not request.get("requested_by_reference"): errors.append("requester reference required")
    try: parse_object(request.get("parameters_json"),"parameters_json")
    except ValueError as exc: errors.append(str(exc))
    return not errors,errors
def validate_delivery(delivery):
    errors=[]
    if delivery.get("delivery_method") not in {"Download","Notification","Email Reference","External Reference"}: errors.append("unsupported delivery method")
    if delivery.get("status")=="Delivered" and not delivery.get("delivered_at"): errors.append("delivered status requires delivered_at")
    if delivery.get("status")=="Failed" and not delivery.get("failure_reason"): errors.append("failed delivery requires failure reason")
    return not errors,errors
