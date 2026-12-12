"""EnergyOne operational dashboard and forecourt measurement report routes."""
def install_forecourt_routes(app, scope, run):
    from fastapi import Request
    from velora import get_count, get_doc, get_list, get_aggregate
    def dashboard_payload(station=None):
        errors=[]
        def safe(key, fn):
            try: return fn()
            except Exception as exc: errors.append({"source":key,"error":str(exc)[:250]}); return None
        station_filter={"fuel_station":station} if station else {}
        station_counts=safe("stations",lambda:get_count("Fuel Station",filters={"disabled":0}))
        station_list=safe("station_list",lambda:get_list("Fuel Station",filters={"disabled":0},fields=["name","station_code","station_name"],order_by="station_name",limit=500))
        open_shifts=safe("open_shifts",lambda:get_count("Station Shift",filters={**station_filter,"status":"Open"}))
        reading_filters={"docstatus":1,**station_filter}
        reading_count=safe("meter_readings",lambda:get_count("Meter Reading",filters=reading_filters))
        meter_totals=safe("meter_totals",lambda:get_aggregate("Meter Reading",["volume_dispensed"],filters=reading_filters))
        tank_count=safe("tanks",lambda:get_count("Tank",filters={**station_filter,"disabled":0}))
        recent_shifts=safe("recent_shifts",lambda:get_list("Station Shift",filters=station_filter,fields=["name","fuel_station","shift_date","shift_label","status","opened_at","closed_at"],order_by="shift_date desc",limit=12))
        recent_readings=safe("recent_readings",lambda:get_list("Meter Reading",filters=station_filter,fields=["name","station_shift","fuel_station","pump","nozzle","volume_dispensed","docstatus"],order_by="modified desc",limit=12))
        settings=safe("settings",lambda:get_doc("EnergyOne Settings","ENERGYONE"))
        integration={"status":settings.erp_integration_status,"detected":bool(settings.erp_integration_detected),"capabilities":settings.erp_capabilities_summary} if settings else None
        return {"kpis":{"stations":station_counts,"open_shifts":open_shifts,"submitted_meter_readings":reading_count,"meter_volume":(meter_totals or {}).get("volume_dispensed"),"tanks":tank_count},"stations_list":station_list,"recent_shifts":recent_shifts,"recent_meter_readings":recent_readings,"erp_integration":integration,"coverage_errors":errors}
    @app.get("/api/energyone/dashboard")
    def energyone_dashboard(request:Request,station:str|None=None): return run(request,lambda:dashboard_payload(station))
    @app.get("/api/energyone/reports/forecourt")
    def energyone_forecourt_report(request:Request,station:str|None=None,start_date:str|None=None,end_date:str|None=None):
        def build():
            filters={}
            if station: filters["fuel_station"]=station
            if start_date and end_date: filters["shift_date"]=["between",[start_date,end_date]]
            elif start_date: filters["shift_date"]=[">=",start_date]
            elif end_date: filters["shift_date"]=["<=",end_date]
            shifts=get_list("Station Shift",filters=filters,fields=["name","fuel_station","shift_date","shift_label","status","opened_at","closed_at"],order_by="shift_date desc",limit=1000)
            names=[row["name"] for row in shifts]
            readings=get_list("Meter Reading",filters={"station_shift":["in",names],"docstatus":1},fields=["name","station_shift","fuel_station","pump","nozzle","opening_meter","closing_meter","test_volume","volume_dispensed"],order_by="modified desc",limit=1000) if names else []
            dips=get_list("Tank Dip",filters={"station_shift":["in",names],"docstatus":1},fields=["name","station_shift","tank","opening_volume","closing_volume","water_level","temperature","density"],order_by="modified desc",limit=1000) if names else []
            return {"shifts":shifts,"meter_readings":readings,"tank_dips":dips}
        return run(request,build)
    @app.get("/api/energyone/integration/status")
    def energyone_integration_status(request:Request):
        return run(request,lambda:{"status":get_doc("EnergyOne Settings","ENERGYONE").erp_integration_status,"detected":get_doc("EnergyOne Settings","ENERGYONE").erp_integration_detected,"capabilities":get_doc("EnergyOne Settings","ENERGYONE").erp_capabilities_summary})

# Batch 60-62 runtime intelligence endpoints: read-only, permission-aware sources.
def install_runtime_intelligence_routes(app, scope, run):
    from fastapi import Request
    from velora import get_list
    from .services.operations_centre import build_operations_snapshot, operations_centre_health
    from .services.runtime_diagnostics import default_runtime_checks
    from .services.framework_runtime_adapters import initialize_framework_runtime_adapters

    def read_rows(doctype, fields, limit=250):
        try:
            return get_list(doctype, fields=fields, order_by="modified desc", limit=limit)
        except Exception:
            return []

    @app.get("/api/energyone/runtime/operations")
    def runtime_operations(request: Request):
        def build():
            automation = read_rows("Operational Automation Execution", ["name", "execution_status", "error_summary", "retry_after", "attempt_number", "automation_rule", "started_at"])
            events = read_rows("Integration Event Queue", ["name", "event_key", "event_type", "event_status", "last_error", "next_attempt_at", "attempt_count"])
            devices = read_rows("Offline Mobile Device", ["name", "device_id", "device_name", "status", "last_seen_at", "revocation_reason"])
            # Device-health is optional and separately permission-scoped.
            health = read_rows("Offline Sync Device Health", ["device_reference", "device_status", "last_sync_at", "last_error"])
            health_by_device = {r.get("device_reference"): {"health": {"Healthy": "Healthy", "Stale": "Warning", "Blocked": "Critical", "Disabled": "Warning"}.get(r.get("device_status"), r.get("device_status")), "last_sync_at": r.get("last_sync_at"), "last_error": r.get("last_error")} for r in health}
            for device in devices:
                device.update(health_by_device.get(device.get("device_id"), {}))
            snapshot = build_operations_snapshot(automation=[{"name": r.get("name"), "status": r.get("execution_status"), "error": r.get("error_summary")} for r in automation],
                events=[{"name": r.get("name"), "event_key": r.get("event_key"), "status": r.get("event_status"), "last_error": r.get("last_error")} for r in events], devices=devices)
            snapshot["health"] = operations_centre_health(snapshot)
            snapshot["recent_automation"] = automation[:30]
            snapshot["recent_events"] = events[:30]
            snapshot["recent_devices"] = devices[:30]
            return snapshot
        return run(request, build)

    @app.get("/api/energyone/runtime/analytics")
    def runtime_analytics(request: Request):
        def build():
            from .services.operational_analytics import build_operational_analytics
            automation = read_rows("Operational Automation Execution", ["name", "execution_status", "error_summary", "started_at", "modified"])
            events = read_rows("Integration Event Queue", ["name", "event_key", "event_type", "event_status", "last_error", "modified"])
            devices = read_rows("Offline Mobile Device", ["name", "device_id", "device_name", "status", "last_seen_at", "modified"])
            return build_operational_analytics(
                automation=[{"name": r.get("name"), "status": r.get("execution_status"), "started_at": r.get("started_at"), "modified": r.get("modified")} for r in automation],
                events=[{"name": r.get("name"), "event_key": r.get("event_key"), "status": r.get("event_status"), "modified": r.get("modified")} for r in events],
                devices=devices, scheduler=[])
        return run(request, build)

    @app.post("/api/energyone/runtime/alerts/evaluate")
    def runtime_alert_evaluation(request: Request, body: dict):
        def build():
            from .services.intelligent_alerts import evaluate_alert_rules
            automation = read_rows("Operational Automation Execution", ["name", "execution_status", "modified"])
            events = read_rows("Integration Event Queue", ["name", "event_status", "modified"])
            devices = read_rows("Offline Mobile Device", ["name", "status", "modified"])
            metrics = {
                "failed_automation": sum(1 for r in automation if r.get("execution_status") in {"Failed", "Retrying"}),
                "dead_letter_events": sum(1 for r in events if r.get("event_status") == "Dead Letter"),
                "failed_events": sum(1 for r in events if r.get("event_status") == "Failed"),
                "device_count": len(devices),
                "revoked_devices": sum(1 for r in devices if r.get("status") == "Revoked"),
            }
            return evaluate_alert_rules(body.get("rules") or [], metrics)
        return run(request, build)

    @app.get("/api/energyone/runtime/performance")
    def runtime_performance(request: Request):
        def build():
            from .services.operational_performance import build_operational_performance
            automation = read_rows("Operational Automation Execution", ["name", "execution_status", "started_at", "modified"])
            events = read_rows("Integration Event Queue", ["name", "event_status", "modified"])
            devices = read_rows("Offline Mobile Device", ["name", "status", "modified"])
            return build_operational_performance(
                automation=[{"status": r.get("execution_status")} for r in automation],
                events=[{"status": r.get("event_status")} for r in events], devices=devices, scheduler=[])
        return run(request, build)

    @app.get("/api/energyone/runtime/diagnostics")
    def runtime_diagnostics(request: Request):
        def build():
            try:
                status = initialize_framework_runtime_adapters()
            except Exception as exc:
                status = {"framework_runtime": "Unavailable: " + str(exc)[:200]}
            return default_runtime_checks(status)
        return run(request, build)
