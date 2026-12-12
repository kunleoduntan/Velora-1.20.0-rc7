"""Batch 36 validation helpers for mobile field experience definitions."""
import json
ALLOWED_FIELD_TYPES={"text","number","date","datetime","select","checkbox","photo","signature","gps","barcode"}
def parse_object(value,label):
    if isinstance(value,dict): return value
    try: obj=json.loads(value or "{}")
    except (TypeError,json.JSONDecodeError) as exc: raise ValueError(f"{label} must be valid JSON") from exc
    if not isinstance(obj,dict): raise ValueError(f"{label} must be a JSON object")
    return obj
def validate_form_schema(schema):
    if isinstance(schema,str): schema=parse_object(schema,"form schema")
    fields=schema.get("fields",[])
    if not isinstance(fields,list): return False,["fields must be a list"]
    errors=[]; seen=set()
    for f in fields:
        if not isinstance(f,dict): errors.append("each field must be an object"); continue
        key=f.get("fieldname")
        if not key: errors.append("fieldname is required")
        elif key in seen: errors.append(f"duplicate fieldname: {key}")
        else: seen.add(key)
        if f.get("type") not in ALLOWED_FIELD_TYPES: errors.append(f"unsupported field type: {f.get('type')}")
        if f.get("required") and f.get("type")=="checkbox": continue
    return not errors,errors
def validate_assignment(assignment):
    errors=[]
    if not assignment.get("task_reference"): errors.append("task_reference required")
    if not assignment.get("assigned_to_reference"): errors.append("assigned_to_reference required")
    start=assignment.get("scheduled_start"); end=assignment.get("scheduled_end")
    if start and end and end<start: errors.append("scheduled_end cannot precede scheduled_start")
    if assignment.get("status") in {"Assigned","Accepted","In Progress"} and not assignment.get("profile"): errors.append("active assignment requires experience profile")
    return not errors,errors
def validate_checklist(items):
    if isinstance(items,str):
        try: items=json.loads(items)
        except json.JSONDecodeError: return False,["checklist must be valid JSON"]
    if not isinstance(items,list): return False,["checklist items must be a list"]
    errors=[]; ids=set()
    for item in items:
        if not isinstance(item,dict): errors.append("checklist item must be an object"); continue
        ident=item.get("id")
        if not ident: errors.append("checklist item id required")
        elif ident in ids: errors.append(f"duplicate checklist item id: {ident}")
        else: ids.add(ident)
        if not item.get("label"): errors.append("checklist item label required")
    return not errors,errors
