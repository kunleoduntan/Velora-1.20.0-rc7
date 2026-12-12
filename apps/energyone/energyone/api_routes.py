"""Batch 49-50 EnergyOne runtime and mobile-sync API routes."""
from fastapi import Request, HTTPException

from energyone.services.operational_runtime_api import runtime_health, validate_operational_payload
from energyone.services.device_security_runtime import validate_sync_request, issue_device_token

_sync_adapter = None
_event_adapter = None
_automation_adapter = None

from energyone.forecourt_routes import install_forecourt_routes, install_runtime_intelligence_routes

def register_event_adapter(adapter):
    required=("enqueue_event", "process_events")
    if not all(callable(getattr(adapter,name,None)) for name in required):
        raise ValueError("Event adapter must implement enqueue_event and process_events")
    global _event_adapter
    _event_adapter=adapter

def register_automation_adapter(adapter):
    required=("load_matching_rules", "execute_event")
    if not all(callable(getattr(adapter,name,None)) for name in required):
        raise ValueError("Automation adapter must implement load_matching_rules and execute_event")
    global _automation_adapter
    _automation_adapter=adapter

def register_sync_adapter(adapter):
    required=("load_device", "process_sync")
    if not all(callable(getattr(adapter,name,None)) for name in required):
        raise ValueError("Sync adapter must implement load_device and process_sync")
    global _sync_adapter
    _sync_adapter=adapter

def install_routes(app, scope, run):
    # Wire persistent Framework adapters before route handlers become available.
    try:
        from energyone.services.framework_runtime_adapters import initialize_framework_runtime_adapters
        initialize_framework_runtime_adapters()
    except Exception:
        # Route registration remains available; endpoints return explicit 503 when adapters are absent.
        pass
    @app.get("/api/energyone/runtime/health", operation_id="energyone_runtime_health")
    def health(request: Request):
        return run(request, lambda: runtime_health({"scheduler":"Ready" if _sync_adapter else "Not Configured", "mobile_sync":"Ready" if _sync_adapter else "Not Configured"}))

    @app.post("/api/energyone/operations/validate", operation_id="energyone_validate_operational_payload")
    def validate_operations(request: Request, body: dict):
        def fn():
            doctype=body.get("doctype")
            payload=body.get("payload")
            ok,errors=validate_operational_payload(doctype,payload)
            if not ok:
                raise HTTPException(status_code=422,detail={"errors":errors})
            return {"valid":True,"doctype":doctype,"payload_fields":sorted(payload.keys())}
        return run(request,fn)

    @app.post("/api/energyone/mobile/register", operation_id="energyone_mobile_register_device")
    def register_device(request: Request, body: dict):
        def fn():
            from velora.permissions import check_permission, get_session
            from velora.meta.registry import registry
            from velora.document import get_doc
            from datetime import datetime, timedelta, timezone
            check_permission(registry.get("Offline Mobile Device"), "create")
            session=get_session()
            token,digest=issue_device_token()
            now=datetime.now(timezone.utc)
            doc=get_doc({"doctype":"Offline Mobile Device","device_id":body.get("device_id"),"device_name":body.get("device_name"),"user_reference":session.user,"device_type":body.get("device_type") or "Other","status":"Pending","credential_digest":digest,"registered_at":now.isoformat(),"expires_at":(now+timedelta(days=90)).isoformat()})
            doc.insert()
            # The raw token is returned only once. Stored credentials are digests. Device requires manager activation.
            return {"device_name":doc.name,"device_id":doc.device_id,"status":"Pending","activation_required":True,"token":token,"token_expires_at":doc.expires_at}
        return run(request,fn)

    @app.post("/api/energyone/integration/events", operation_id="energyone_enqueue_integration_event")
    def enqueue_integration_event(request: Request, body: dict):
        def fn():
            if _event_adapter is None: raise HTTPException(status_code=503,detail="Integration event adapter is not configured")
            from velora.permissions import check_permission
            from velora.meta.registry import registry
            check_permission(registry.get("Integration Event Queue"),"create")
            from energyone.services.integration_event_runtime import make_event_key, validate_event
            payload=body.get("payload")
            event={"event_type":body.get("event_type"),"source_system":body.get("source_system"),"source_reference":body.get("source_reference"),"payload":payload,"event_status":"Queued","max_attempts":body.get("max_attempts",5)}
            ok,errors=validate_event(event)
            if not ok: raise HTTPException(status_code=422,detail={"errors":errors})
            event["event_key"]=make_event_key(event["event_type"],event["source_system"],event["source_reference"],payload,body.get("event_key"))
            return _event_adapter.enqueue_event(event)
        return run(request,fn)

    @app.post("/api/energyone/automation/execute", operation_id="energyone_execute_operational_automation")
    def execute_automation(request: Request, body: dict):
        def fn():
            if _automation_adapter is None: raise HTTPException(status_code=503,detail="Automation adapter is not configured")
            from velora.permissions import check_permission
            from velora.meta.registry import registry
            check_permission(registry.get("Operational Automation Rule"),"write")
            event=body.get("event")
            if not isinstance(event,dict) or not event.get("event_type"): raise HTTPException(status_code=422,detail="event_type and event object required")
            rules=_automation_adapter.load_matching_rules(event)
            return _automation_adapter.execute_event(event,rules)
        return run(request,fn)

    @app.post("/api/energyone/mobile/devices/{device_id}/lifecycle", operation_id="energyone_mobile_device_lifecycle")
    def mobile_device_lifecycle(request: Request, device_id: str, body: dict):
        def fn():
            from velora.permissions import check_permission
            from velora.meta.registry import registry
            from velora import get_list, get_doc
            from energyone.services.mobile_sync_execution import validate_device_lifecycle_transition
            check_permission(registry.get("Offline Mobile Device"), "write")
            rows=get_list("Offline Mobile Device",filters={"device_id":device_id},fields=["name","status"],limit=1,ignore_permissions=True)
            if not rows: raise HTTPException(status_code=404,detail="Device not found")
            target=body.get("status")
            current=rows[0]["status"]
            if not validate_device_lifecycle_transition(current,target): raise HTTPException(status_code=422,detail=f"Invalid device transition {current} -> {target}")
            doc=get_doc("Offline Mobile Device",rows[0]["name"],ignore_permissions=True)
            doc.status=target
            if target=="Revoked": doc.credential_digest=None; doc.revocation_reason=body.get("reason") or "Revoked by authorized administrator"
            doc.save(ignore_permissions=True)
            return {"device_id":device_id,"previous_status":current,"status":target,"credential_revoked":target=="Revoked"}
        return run(request,fn)

    @app.post("/api/energyone/mobile/sync", operation_id="energyone_mobile_sync")
    def mobile_sync(request: Request, body: dict):
        def fn():
            if _sync_adapter is None:
                raise HTTPException(status_code=503,detail="Mobile sync adapter is not configured")
            token=request.headers.get("authorization","")
            if not token.lower().startswith("bearer "):
                raise HTTPException(status_code=401,detail="Bearer device credential required")
            device_id=body.get("device_id")
            device=_sync_adapter.load_device(device_id)
            if not device:
                raise HTTPException(status_code=401,detail="Unknown device")
            valid,errors=validate_sync_request(device,token[7:].strip(),device.get("credential_digest"),body.get("package") or {},body.get("payload"))
            if not valid:
                raise HTTPException(status_code=401,detail={"errors":errors})
            from velora.permissions import get_session, check_permission, check_field_write, check_document_permission
            from velora.meta.registry import registry
            from energyone.services.device_security_runtime import validate_device_user
            session=get_session(); owner_ok,owner_error=validate_device_user(device.get("user_reference"),session.user)
            if not owner_ok: raise HTTPException(status_code=403,detail=owner_error)
            payload=body.get("payload")
            records=payload.get("records") if isinstance(payload,dict) else payload
            if not isinstance(records,list): raise HTTPException(status_code=422,detail="Payload must contain a records list")
            for record in records:
                if not isinstance(record,dict): raise HTTPException(status_code=422,detail="Sync record must be an object")
                doctype=record.get("doctype"); values=record.get("payload")
                if not isinstance(values,dict): raise HTTPException(status_code=422,detail="Record payload must be an object")
                meta=registry.get(doctype)
                check_permission(meta,"write" if values.get("name") else "create")
                check_field_write(doctype,{k:v for k,v in values.items() if k!="name"})
                if values.get("name"): check_document_permission(meta,"write",str(values["name"]))
            # Adapter owns transactional persistence, duplicate protection and conflict classification.
            return _sync_adapter.process_sync(device,body.get("package") or {},payload)
        return run(request,fn)

    install_forecourt_routes(app, scope, run)
    install_runtime_intelligence_routes(app, scope, run)

