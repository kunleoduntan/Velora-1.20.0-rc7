"""Embedded optional Velora ERP adapter primitives and integration processing."""
from __future__ import annotations
import importlib.util
import json
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

CAPABILITY_MODULES = {
    "Accounting": ("velora_erp",), "Inventory": ("velora_erp",), "Tax": ("velora_erp",),
    "Banking": ("velora_erp",), "Purchasing": ("velora_erp",), "Fixed Assets": ("velora_erp",),
}
TRANSFORMS = {
    "identity": lambda value: value,
    "uppercase": lambda value: str(value).upper() if value is not None else None,
    "lowercase": lambda value: str(value).lower() if value is not None else None,
    "decimal": lambda value: str(Decimal(str(value or 0))),
    "integer": lambda value: int(value or 0),
    "boolean": lambda value: bool(value),
    "iso_date": lambda value: str(value)[:10] if value else None,
}

def detect_adapter():
    present = importlib.util.find_spec("velora_erp") is not None
    return {"detected": bool(present), "status": "Detected - Configuration Required" if present else "Standalone",
            "capabilities": list(CAPABILITY_MODULES) if present else [],
            "capability_validation": "package-level; live validation required" if present else "not applicable",
            "detected_at": datetime.now(timezone.utc)}

def validate_mapping(mapping):
    required = ("integration_event", "target_doctype", "target_field", "source_field")
    missing = [key for key in required if not str(mapping.get(key) or "").strip()]
    if missing: raise ValueError("Required mapping fields missing: " + ", ".join(missing))
    mtype = str(mapping.get("mapping_type") or "Direct")
    if mtype not in ("Direct", "Constant", "Lookup", "Transform"): raise ValueError("Unsupported mapping type.")
    if mtype == "Constant" and mapping.get("constant_value") is None: raise ValueError("Constant mapping requires a value.")
    if mtype == "Lookup":
        raw = mapping.get("lookup_json")
        if not raw: raise ValueError("Lookup mapping requires lookup JSON.")
        try: lookup = json.loads(raw) if isinstance(raw, str) else raw
        except Exception as exc: raise ValueError("Lookup configuration must be valid JSON.") from exc
        if not isinstance(lookup, dict): raise ValueError("Lookup configuration must be a JSON object.")
    if mtype == "Transform" and mapping.get("transform_key") not in TRANSFORMS: raise ValueError("Transform key is not in the approved transform registry.")
    return True

def make_idempotency_key(source_doctype, source_name, event, mapping_key=""):
    parts = [str(source_doctype or "").strip(), str(source_name or "").strip(), str(event or "").strip(), str(mapping_key or "").strip()]
    if not all(parts[:3]): raise ValueError("Source DocType, source name and event are required for an idempotency key.")
    return "|".join(parts)

def validate_outbox_payload(payload):
    if isinstance(payload, str):
        try: payload = json.loads(payload)
        except Exception as exc: raise ValueError("Payload must be valid JSON.") from exc
    if not isinstance(payload, (dict, list)): raise ValueError("Integration payload must be a JSON object or array.")
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))

def _get_path(data, path):
    if path in ("", None): return data
    cur = data
    for part in str(path).split("."):
        if isinstance(cur, dict): cur = cur.get(part)
        else: return None
    return cur

def _mapping_value(mapping, payload):
    kind = mapping.get("mapping_type") or "Direct"
    if kind == "Constant": return mapping.get("constant_value")
    value = _get_path(payload, mapping.get("source_field"))
    if kind == "Lookup":
        lookup = mapping.get("lookup_json") or {}
        lookup = json.loads(lookup) if isinstance(lookup, str) else lookup
        return lookup.get(str(value), lookup.get("default"))
    if kind == "Transform":
        return TRANSFORMS[mapping.get("transform_key")](value)
    return value

def build_target_values(mappings, payload):
    """Resolve validated mappings into a target record. Reject duplicate field definitions."""
    target_types = {str(m.get("target_doctype") or "").strip() for m in mappings}
    if len(target_types) != 1 or not next(iter(target_types), ""):
        raise ValueError("One integration event must map to exactly one ERP target DocType.")
    result = {}
    for mapping in mappings:
        validate_mapping(mapping)
        field = str(mapping["target_field"]).strip()
        if field in result: raise ValueError(f"Duplicate target field mapping: {field}")
        result[field] = _mapping_value(mapping, payload)
    return next(iter(target_types)), result

def calculate_retry_delay(attempt, base_seconds=60, max_seconds=86400):
    """Deterministic exponential backoff, capped at 24 hours."""
    try: n = max(1, int(attempt))
    except Exception: n = 1
    return min(int(max_seconds), int(base_seconds) * (2 ** min(n - 1, 20)))

def enqueue_event(source_doctype, source_name, integration_event, payload, mapping_key=""):
    """Create an idempotent durable queue row. Runtime imports are intentionally lazy."""
    from velora import get_list, new_doc
    payload_json = validate_outbox_payload(payload)
    key = make_idempotency_key(source_doctype, source_name, integration_event, mapping_key)
    existing = get_list("ERP Integration Outbox", filters={"idempotency_key": key}, fields=["name", "status", "target_name"], limit=1, ignore_permissions=True)
    if existing: return {"created": False, "name": existing[0]["name"], "status": existing[0].get("status"), "target_name": existing[0].get("target_name")}
    row = new_doc("ERP Integration Outbox", idempotency_key=key, integration_event=integration_event,
                  source_doctype=source_doctype, source_name=source_name, payload_json=payload_json,
                  status="Pending", attempt_count=0, max_attempts=8)
    row.insert(ignore_permissions=True)
    return {"created": True, "name": row.name, "status": "Pending"}

# Only canonical transactional targets; never write directly to ledger/master/security tables.
DRAFT_TARGETS = {"General Journal", "Payment", "Receipt", "Stock Entry"}
PROTECTED_FIELDS = {"approval_status", "approval_comments", "entry_status", "document_status", "status", "workflow_state", "source_doctype", "source_document", "batch_source_row", "posting_batch"}

def validate_live_mapping(mapping):
    """Verify the configured draft target against installed ERP metadata."""
    try:
        validate_mapping(mapping)
        from velora.meta.registry import registry
        meta = registry.get(mapping["target_doctype"])
        if meta.app != "velora_erp" or meta.name not in DRAFT_TARGETS or not meta.is_submittable:
            raise ValueError("Mapping target must be an authorized ERP transaction type.")
        field = meta.get_field(mapping["target_field"])
        if not field or field.read_only or field.fieldname in PROTECTED_FIELDS:
            raise ValueError("Mapping target field is missing, read-only or protected.")
        if mapping.get("submit_after_insert"):
            raise ValueError("Integration creates drafts only. Submit through native ERP authorization.")
        return {"valid": True, "message": "Canonical ERP draft target validated."}
    except Exception as exc:
        return {"valid": False, "message": str(exc)[:500]}

def _check_target_values(meta, values):
    from velora.meta.registry import registry
    for key, value in values.items():
        field = meta.get_field(key)
        if not field or field.read_only or key in PROTECTED_FIELDS:
            raise ValueError(f"Protected or unknown ERP field: {key}")
        if field.is_table:
            if not isinstance(value, list) or any(not isinstance(r, dict) for r in value):
                raise ValueError(f"{key} must be an array of child objects.")
            child = registry.get(field.options)
            for row in value:
                _check_target_values(child, row)

def process_outbox_record(name):
    """Atomic, row-locked creation of a canonical ERP draft; no direct GL access."""
    from velora import db, get_doc, get_list, new_doc
    from velora.db.tables import get_table
    from velora.meta.registry import registry
    from velora.permissions import get_session
    from sqlalchemy import select
    from datetime import timedelta
    if get_session().user != "Administrator":
        raise PermissionError("Only the trusted integration worker may process the queue.")
    # Native transactions join their caller; require ownership of this unit of work.
    try:
        db.conn()
    except RuntimeError:
        pass
    else:
        raise RuntimeError("Process integration records outside an existing transaction.")
    table = get_table("ERP Integration Outbox")
    def locked(conn):
        conn.execute(select(table.c.name).where(table.c.name == name).with_for_update()).one()
        return get_doc("ERP Integration Outbox", name)
    try:
        with db.transaction() as conn:
            # Match the source cancellation lock order: source, then outbox.
            candidate = get_doc("ERP Integration Outbox", name)
            if candidate.status in ("Pending", "Failed"):
                from energyone.integration_events import SOURCE_EVENTS
                if SOURCE_EVENTS.get(candidate.source_doctype) != candidate.integration_event:
                    raise ValueError("Unsupported operational source event.")
                source_table = get_table(candidate.source_doctype)
                conn.execute(select(source_table.c.name).where(source_table.c.name == candidate.source_name).with_for_update()).one()
            item = locked(conn)
            if item.status not in ("Pending", "Failed"):
                return {"name": name, "status": item.status, "target_name": item.target_name, "duplicate_safe": True}
            if item.target_name:
                raise ValueError("Existing target requires reconciliation before retry.")
            if int(item.attempt_count or 0) >= int(item.max_attempts or 8) or (item.status == "Failed" and not _retry_is_due(item.next_retry_at)):
                return {"name": name, "status": item.status, "message": "Retry not eligible."}
            from energyone.integration_events import SOURCE_EVENTS, _source_payload
            if SOURCE_EVENTS.get(item.source_doctype) != item.integration_event or registry.get(item.source_doctype).app != "energyone":
                raise ValueError("Unsupported operational source event.")
            source = get_doc(item.source_doctype, item.source_name)
            if source.docstatus != 1:
                raise ValueError("Operational source is not submitted.")
            payload = _source_payload(source, item.source_doctype)
            if validate_outbox_payload(payload) != validate_outbox_payload(item.payload_json):
                raise ValueError("Source payload has changed; review the queue record.")
            mappings = get_list("ERP Integration Mapping", filters={"integration_event":item.integration_event,"source_doctype":item.source_doctype,"is_active":1,"validated":1}, fields=["name","integration_event","source_doctype","target_doctype","target_field","source_field","mapping_type","constant_value","lookup_json","transform_key","submit_after_insert"], limit=501, ignore_permissions=True)
            if not mappings or len(mappings)>500:
                raise ValueError("No complete active validated mapping set.")
            for mapping in mappings:
                live = validate_live_mapping(mapping)
                if not live["valid"]: raise ValueError(live["message"])
            target_type, values = build_target_values(mappings, payload)
            _check_target_values(registry.get(target_type), values)
            target = new_doc(target_type, **values).insert()
            if target.docstatus != 0: raise ValueError("Integration target must remain a draft.")
            item.update(dict(status="Draft Created",attempt_count=int(item.attempt_count or 0)+1,last_attempt_at=datetime.now(timezone.utc),next_retry_at=None,last_error=None,target_doctype=target_type,target_name=target.name,current_target_name=target.name,mapping_snapshot_json=json.dumps(mappings,sort_keys=True,default=str))).save(ignore_permissions=True)
            return {"name":name,"status":"Draft Created","target_doctype":target_type,"target_name":target.name,"created_as_draft":True,"submitted":False}
    except Exception as exc:
        # The failed target transaction is rolled back before the failure is recorded.
        with db.transaction() as conn:
            item=locked(conn)
            if item.status not in ("Pending","Failed") or item.target_name:
                return {"name":name,"status":item.status,"target_name":item.target_name}
            attempt=int(item.attempt_count or 0)+1
            delay=calculate_retry_delay(attempt)
            item.update(dict(status="Failed",attempt_count=attempt,last_attempt_at=datetime.now(timezone.utc),next_retry_at=datetime.now(timezone.utc)+timedelta(seconds=delay),last_error=str(exc)[:2000])).save(ignore_permissions=True)
            return {"name":name,"status":"Failed","error":str(exc)[:500],"retry_delay_seconds":delay}

def _retry_is_due(value, now=None):
    if not value: return True
    now = now or datetime.now(timezone.utc)
    try:
        if isinstance(value, str): value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if value.tzinfo is None: return value <= now.replace(tzinfo=None)
        return value <= now
    except Exception:
        # Unknown retry timestamp formats are not treated as due.
        return False

def process_pending(limit=25):
    """Batch worker. Pending/Failed queue rows are processed with retry eligibility checks."""
    from velora import db
    from velora.db.tables import get_table
    from velora.permissions import get_session
    from sqlalchemy import select, or_, and_, func
    if get_session().user != "Administrator":
        raise PermissionError("Only the trusted integration worker may process the queue.")
    now = datetime.now(timezone.utc)
    t = get_table("ERP Integration Outbox")
    with db.transaction() as conn:
        names = conn.execute(select(t.c.name).where(
            t.c.status.in_(["Pending", "Failed"]),
            func.coalesce(t.c.attempt_count, 0) < func.coalesce(t.c.max_attempts, 8),
            or_(t.c.status == "Pending", and_(t.c.status == "Failed",
                or_(t.c.next_retry_at.is_(None), t.c.next_retry_at <= now)))
        ).order_by(t.c.creation, t.c.name).limit(max(1, min(int(limit or 25), 100)))).scalars().all()
    results = [process_outbox_record(name) for name in names]
    return {"processed": len(results), "results": results}

# Native scheduler commits each queue item separately.
process_pending.manages_transactions = True
