"""Optional operational-data synchronization to Velora ERP."""
from __future__ import annotations
SOURCE_EVENTS = {"Meter Reading": "Forecourt Meter Reading", "MeterReading": "Forecourt Meter Reading"}
PAYLOAD_FIELDS = {"Meter Reading": ["station_shift", "fuel_station", "pump", "nozzle", "opening_meter", "closing_meter", "test_volume", "volume_dispensed", "remarks"], "MeterReading": ["station_shift", "fuel_station", "pump", "nozzle", "opening_meter", "closing_meter", "test_volume", "volume_dispensed", "remarks"]}
def _source_payload(doc, doctype):
    payload = {"source_doctype": doctype, "source_name": doc.name}
    for field in PAYLOAD_FIELDS.get(doctype, []):
        value = getattr(doc, field, None)
        if value is not None: payload[field] = value
    return payload
def enqueue_configured_event(doc, method=None):
    doctype = getattr(doc, "doctype", None) or doc.__class__.__name__
    event = SOURCE_EVENTS.get(doctype)
    if not event: return {"queued": False, "reason": "No configured source event."}
    from energyone.services.erp_adapter import enqueue_event
    from velora import get_list
    from velora.meta.registry import registry
    if "General Journal" not in registry._doctypes:
        return {"queued": False, "reason": "ERP not installed."}
    mappings = get_list("ERP Integration Mapping", filters={"integration_event": event, "source_doctype": doctype, "is_active": 1, "validated": 1}, fields=["name"], limit=1, ignore_permissions=True)
    if not mappings:
        return {"queued": False, "reason": "No active validated mapping."}
    # Once explicitly configured, queue creation is part of operational submission.
    # Do not suppress errors that would silently lose the accounting integration.
    result = enqueue_event(doctype, doc.name, event, _source_payload(doc, doctype))
    return {"queued": True, **result}

# Batch 54-56: framework queue + configurable operational automation events.
PAYLOAD_FIELDS.update({
    "Tank Dip": ["station_shift", "tank", "opening_volume", "closing_volume", "water_level", "temperature", "density", "remarks"],
    "HSE Incident": ["incident_type", "severity", "operational_facility", "incident_datetime", "description", "status"],
    "Maintenance Work Order": ["work_order_type", "equipment_reference", "operational_facility", "priority", "status", "description"],
    "Well Production Daily Report": ["well_reference", "report_date", "oil_volume", "gas_volume", "water_volume", "remarks"],
    "Pipeline Operational Log": ["pipeline_reference", "log_datetime", "flow_rate", "pressure", "temperature", "remarks"],
})
AUTOMATION_EVENT_DOCTYPES = {
    "Meter Reading": "Operational Meter Reading Submitted",
    "Tank Dip": "Tank Dip Submitted",
    "HSE Incident": "HSE Incident Submitted",
    "Maintenance Work Order": "Maintenance Work Order Submitted",
    "Well Production Daily Report": "Well Production Report Submitted",
    "Pipeline Operational Log": "Pipeline Operational Log Submitted",
}

def enqueue_operational_automation_event(doc, method=None):
    """Queue submitted operational document for configured automation rules."""
    doctype=getattr(doc,"doctype",None) or doc.__class__.__name__
    event_type=AUTOMATION_EVENT_DOCTYPES.get(doctype)
    if not event_type:
        return {"queued":False,"reason":"No automation event configured for doctype"}
    payload={"source_doctype":doctype,"source_reference":getattr(doc,"name",None)}
    # Snapshot only fields declared by this operational event mapping.
    fields=PAYLOAD_FIELDS.get(doctype,[])
    for field in fields:
        value=getattr(doc,field,None)
        if value is not None: payload[field]=value
    from energyone.services.integration_event_runtime import make_event_key
    from energyone.services.framework_runtime_adapters import FrameworkIntegrationEventQueueAdapter
    key=make_event_key(event_type,"EnergyOne",payload.get("source_reference"),payload)
    try:
        result=FrameworkIntegrationEventQueueAdapter().enqueue({"event_key":key,"event_type":event_type,"source_system":"EnergyOne","source_reference":payload.get("source_reference"),"payload":payload,"max_attempts":5})
        return {"queued":True,**result}
    except Exception as exc:
        return {"queued":False,"reason":str(exc)[:300]}
