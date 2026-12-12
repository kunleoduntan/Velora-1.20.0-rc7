"""Batches 54-56: persistent Framework adapters for automation, event queue and mobile sync.

All adapters use Velora's current-site transaction/document APIs. No company field is
introduced; database isolation remains the framework tenancy boundary.
"""
from __future__ import annotations
from datetime import datetime, timezone
import json


def _now():
    return datetime.now(timezone.utc)


def _iso(value):
    return value.isoformat() if hasattr(value, "isoformat") else value


def _framework():
    from velora.db import transaction
    from velora.db.tables import get_table
    from velora.document import get_doc
    from sqlalchemy import select, update, insert
    from sqlalchemy.exc import IntegrityError
    return transaction, get_table, get_doc, select, update, insert, IntegrityError


class FrameworkAutomationPersistenceAdapter:
    """Durable idempotent Operational Automation Execution persistence."""
    def claim_execution(self, claim):
        transaction, get_table, get_doc, select, update, insert, IntegrityError = _framework()
        table = get_table("Operational Automation Execution")
        key = claim["idempotency_key"]
        now = claim.get("started_at") or _now().isoformat()
        with transaction() as conn:
            existing=conn.execute(select(table.c.name,table.c.execution_status,table.c.attempt_number).where(table.c.idempotency_key==key).limit(1)).first()
            if existing:
                name,status,attempt=existing
                maximum=int((claim.get("rule") or {}).get("max_attempts") or 3)
                if status in {"Succeeded","Running","Skipped"} or int(attempt or 0)>=maximum:
                    return False
                changed=conn.execute(update(table).where(table.c.name==name).where(table.c.execution_status=="Failed").values(
                    execution_status="Running",started_at=now,finished_at=None,attempt_number=int(attempt or 0)+1,error_summary=None,retry_after=None))
                return bool(changed.rowcount)
        try:
            doc = get_doc({"doctype":"Operational Automation Execution",
                "automation_rule":claim["rule"].get("name") or claim["rule"].get("rule_id"),
                "trigger_event_key":claim["event_key"], "idempotency_key":key,
                "execution_status":"Running", "started_at":now,
                "attempt_number":int(claim.get("attempt_number") or 1),
                "source_doctype":(claim.get("event") or {}).get("source_doctype"),
                "source_reference":(claim.get("event") or {}).get("source_reference")})
            doc.insert(ignore_permissions=True)
            return True
        except IntegrityError:
            return False

    def finish_execution(self, key, status, result=None, error=None, retry_after=None):
        transaction, get_table, get_doc, select, update, insert, IntegrityError = _framework()
        table=get_table("Operational Automation Execution")
        with transaction() as conn:
            row=conn.execute(select(table.c.name).where(table.c.idempotency_key==key).limit(1)).first()
        if not row:
            raise ValueError("automation execution claim not found")
        doc=get_doc("Operational Automation Execution",row[0],ignore_permissions=True)
        doc.execution_status=status
        doc.finished_at=_now().isoformat() if status in {"Succeeded","Failed","Skipped"} else None
        doc.action_result_json=json.dumps(result,sort_keys=True,default=str) if result is not None else None
        doc.error_summary=(str(error)[:2000] if error else None)
        doc.retry_after=_iso(retry_after)
        doc.save(ignore_permissions=True)
        return doc.name

    def load_enabled_rules(self, event_type=None, limit=500):
        from velora import get_list
        filters={"enabled":1}
        if event_type: filters["trigger_event"]=event_type
        rows=get_list("Operational Automation Rule",filters=filters,
            fields=["name","rule_name","enabled","trigger_event","trigger_doctype","condition_json","action_type","action_config_json","priority","cooldown_minutes","max_attempts","idempotency_strategy","custom_key_expression","framework_workflow_reference"],
            order_by="modified desc",limit=max(1,min(int(limit),500)),ignore_permissions=True)
        result=[]
        for row in rows:
            row["name"] = row.get("name")
            try: row["condition"] = json.loads(row.get("condition_json") or "{}")
            except Exception: row["condition"] = {"__invalid_json__":True}
            try: row["action_config"] = json.loads(row.get("action_config_json") or "{}")
            except Exception: row["action_config"] = {"__invalid_json__":True}
            result.append(row)
        return result

    def load_matching_rules(self,event):
        event_type=event.get("event_type")
        source_doctype=event.get("source_doctype")
        rules=self.load_enabled_rules(event_type)
        return [r for r in rules if not r.get("trigger_doctype") or not source_doctype or r.get("trigger_doctype")==source_doctype]

    def execute_event(self,event,rules):
        from .automation_runtime import execute_event
        from velora.db import transaction
        from .automation_runtime import register_automation_action
        for action,handler in _automation_action_handlers().items(): register_automation_action(action,handler)
        handlers=_automation_action_handlers()
        with transaction():
            result=execute_event(event,rules,self,handlers)
            failed=[x for x in result.get("outcomes",[]) if x.get("status")=="Failed"]
            if failed: raise RuntimeError("Automation action failures: "+json.dumps(failed,default=str)[:1500])
            return result


class FrameworkIntegrationEventQueueAdapter:
    """Persistent queue with row-lock claims, bounded retries and dead-lettering."""
    def enqueue(self, event):
        from velora import new_doc, get_list
        existing=get_list("Integration Event Queue",filters={"event_key":event["event_key"]},fields=["name","event_status"],limit=1,ignore_permissions=True)
        if existing: return {"created":False,"name":existing[0]["name"],"status":existing[0]["event_status"]}
        doc=new_doc("Integration Event Queue",event_key=event["event_key"],event_type=event["event_type"],
            source_system=event.get("source_system"),source_reference=event.get("source_reference"),
            payload_json=json.dumps(event.get("payload") or {},sort_keys=True,default=str),event_status="Queued",
            attempt_count=0,max_attempts=int(event.get("max_attempts") or 5),correlation_id=event.get("correlation_id"))
        try:
            doc.insert(ignore_permissions=True)
            return {"created":True,"name":doc.name,"status":"Queued"}
        except Exception as exc:
            # Concurrent enqueue: unique event_key is the authoritative idempotency guard.
            duplicate=get_list("Integration Event Queue",filters={"event_key":event["event_key"]},fields=["name","event_status"],limit=1,ignore_permissions=True)
            if duplicate: return {"created":False,"name":duplicate[0]["name"],"status":duplicate[0]["event_status"]}
            raise exc

    def claim_due_events(self, now=None, limit=50):
        transaction, get_table, get_doc, select, update, insert, IntegrityError = _framework()
        table=get_table("Integration Event Queue"); current=now or _now()
        claimed=[]
        with transaction() as conn:
            stmt=select(table).where(table.c.event_status.in_(["Queued","Failed"])).where(
                (table.c.next_attempt_at.is_(None)) | (table.c.next_attempt_at<=current)).order_by(table.c.creation.asc()).limit(max(1,min(int(limit),200))).with_for_update(skip_locked=True)
            rows=conn.execute(stmt).mappings().all()
            for row in rows:
                changed=conn.execute(update(table).where(table.c.name==row["name"]).where(table.c.event_status.in_(["Queued","Failed"])).values(event_status="Processing",attempt_count=int(row.get("attempt_count") or 0)+1,last_attempt_at=current,next_attempt_at=None))
                if changed.rowcount:
                    claimed.append(dict(row, event_status="Processing",attempt_count=int(row.get("attempt_count") or 0)+1))
        for item in claimed:
            try: item["payload"]=json.loads(item.get("payload_json") or "{}")
            except Exception: item["payload"]={}
        return claimed

    def complete_event(self, key, result=None, now=None):
        from velora import get_list, get_doc
        rows=get_list("Integration Event Queue",filters={"event_key":key},fields=["name"],limit=1,ignore_permissions=True)
        if not rows: raise ValueError("event not found")
        doc=get_doc("Integration Event Queue",rows[0]["name"],ignore_permissions=True)
        doc.event_status="Succeeded"; doc.completed_at=_iso(now or _now()); doc.last_error=None
        doc.save(ignore_permissions=True)

    def fail_event(self, key, detail, now=None, dead_letter=False):
        from velora import get_list, get_doc
        from .integration_event_runtime import next_retry
        rows=get_list("Integration Event Queue",filters={"event_key":key},fields=["name","attempt_count","max_attempts"],limit=1,ignore_permissions=True)
        if not rows: raise ValueError("event not found")
        doc=get_doc("Integration Event Queue",rows[0]["name"],ignore_permissions=True)
        attempts=int(doc.attempt_count or 0); maximum=int(doc.max_attempts or 5)
        final=bool(dead_letter or attempts>=maximum)
        doc.event_status="Dead Letter" if final else "Failed"
        doc.last_error=str(detail)[:2000]; doc.next_attempt_at=None if final else next_retry(attempts,now or _now())
        doc.save(ignore_permissions=True)

    def enqueue_event(self,event):
        return self.enqueue(event)

    def process_events(self,now=None,limit=50):
        from .integration_event_runtime import process_queue_tick
        from .integration_event_runtime import _event_handlers
        return process_queue_tick(self,_event_handlers,now,limit)


class FrameworkMobileSyncPersistenceAdapter:
    """Transactional mobile sync record adapter, revision checks and idempotent audit."""
    def load_device(self,device_id):
        from velora import get_list
        rows=get_list("Offline Mobile Device",filters={"device_id":device_id},fields=["name","device_id","device_name","user_reference","device_type","status","credential_digest","registered_at","last_seen_at","expires_at","revocation_reason"],limit=1,ignore_permissions=True)
        return rows[0] if rows else None

    def process_sync(self,device,package,payload):
        from .offline_sync_runtime import validate_offline_package
        from .mobile_sync_execution import process_framework_mobile_sync
        package_data={"package_id":package.get("package_id"),"device_id":package.get("device_id"),"issued_at":package.get("issued_at"),"expires_at":package.get("expires_at"),"package_version":package.get("package_version"),"payload_checksum":package.get("payload_checksum"),"status":package.get("status") or "Issued"}
        ok,errors=validate_offline_package(package_data,payload)
        if not ok: raise ValueError("Offline package validation failed: "+"; ".join(errors))
        if package_data["device_id"]!=device.get("device_id"): raise ValueError("Package device binding mismatch")
        if package_data["status"] in {"Expired","Revoked"}: raise ValueError("Offline package is not valid for sync")
        if isinstance(payload,dict): records=payload.get("records")
        else: records=payload
        if not isinstance(records,list): raise ValueError("Mobile sync payload must contain a records list")
        return process_framework_mobile_sync(device["device_id"],package_data["package_id"],records,package_data["package_version"])

    def classify_and_apply(self, prepared):
        from velora import get_doc
        from velora.meta.registry import registry
        from velora.db import transaction
        from velora.db.tables import get_table
        from sqlalchemy import select
        from sqlalchemy.exc import IntegrityError
        from .operational_runtime_api import ALLOWED_OPERATIONAL_DOCTYPES, validate_operational_payload
        from .offline_sync_runtime import sync_result
        item=prepared; doctype=item["doctype"]; payload=dict(item["payload"])
        ok,errors=validate_operational_payload(doctype,payload)
        if not ok: return sync_result("Rejected",item["local_record_id"],item["idempotency_key"],"; ".join(errors))
        table=get_table("Offline Sync Transaction")
        # Idempotency lookup and audit insert share the target-document transaction.
        try:
            with transaction() as conn:
                existing=conn.execute(select(table.c.name).where(table.c.sync_key==item["idempotency_key"]).limit(1)).first()
                if existing: return sync_result("Duplicate",item["local_record_id"],item["idempotency_key"],"already processed")
                meta=registry.get(doctype)
                # Sync may write business value fields only; never system columns or protected metadata.
                allowed={f.fieldname for f in getattr(meta,"value_fields",[]) if not getattr(f,"read_only",False)}
                allowed.discard("docstatus"); allowed.discard("owner"); allowed.discard("modified"); allowed.discard("creation")
                if any(field not in allowed for field in payload if field!="name"):
                    bad=sorted(field for field in payload if field!="name" and field not in allowed)
                    return sync_result("Rejected",item["local_record_id"],item["idempotency_key"],f"protected or unknown fields: {bad}")
                record_name=payload.pop("name",None)
                target=None
                if record_name:
                    try: target=get_doc(doctype,record_name,ignore_permissions=True)
                    except Exception: target=None
                if target:
                    current_revision=str(getattr(target,"modified","") or "")
                    base=item.get("base_revision")
                    if base is not None and str(base)!=current_revision:
                        audit=get_doc({"doctype":"Offline Sync Transaction","sync_key":item["idempotency_key"],"package_reference":item["package_id"],"device_reference":item["device_id"],"local_record_id":item["local_record_id"],"payload_checksum":item["payload_checksum"],"base_revision":str(base),"server_revision":current_revision,"sync_status":"Conflict","rejection_reason":"base revision does not match server revision"})
                        audit.insert(ignore_permissions=True)
                        return sync_result("Conflict",item["local_record_id"],item["idempotency_key"],"revision conflict")
                    for field,value in payload.items(): setattr(target,field,value)
                    target.save(ignore_permissions=True)
                else:
                    if record_name: payload["name"]=record_name
                    target=get_doc({"doctype":doctype,**payload}); target.insert(ignore_permissions=True)
                audit=get_doc({"doctype":"Offline Sync Transaction","sync_key":item["idempotency_key"],"package_reference":item["package_id"],"device_reference":item["device_id"],"local_record_id":item["local_record_id"],"payload_checksum":item["payload_checksum"],"base_revision":str(item.get("base_revision") or ""),"server_revision":str(getattr(target,"modified","") or ""),"sync_status":"Accepted"})
                audit.insert(ignore_permissions=True)
                return sync_result("Accepted",item["local_record_id"],item["idempotency_key"])
        except IntegrityError:
            return sync_result("Duplicate",item["local_record_id"],item["idempotency_key"],"idempotency collision or duplicate audit key")

    def record_batch(self, batch_key, device_id, package_id, counts, total, package_version=None):
        from velora import get_doc, get_list
        existing=get_list("Offline Sync Batch Summary",filters={"batch_key":batch_key},fields=["name"],limit=1,ignore_permissions=True)
        if existing:
            batch_name=existing[0]["name"]
        else:
            status="Completed" if counts.get("Retryable Error",0)==0 and counts.get("Rejected",0)==0 and counts.get("Conflict",0)==0 else "Completed with Errors"
            doc=get_doc({"doctype":"Offline Sync Batch Summary","batch_key":batch_key,"device_reference":device_id,"package_reference":package_id,"received_at":_now().isoformat(),"total_records":total,"accepted_records":counts.get("Accepted",0),"rejected_records":counts.get("Rejected",0)+counts.get("Retryable Error",0),"duplicate_records":counts.get("Duplicate",0),"conflict_records":counts.get("Conflict",0),"batch_status":status})
            try:
                doc.insert(ignore_permissions=True)
                batch_name=doc.name
            except Exception:
                duplicate=get_list("Offline Sync Batch Summary",filters={"batch_key":batch_key},fields=["name"],limit=1,ignore_permissions=True)
                if not duplicate: raise
                batch_name=duplicate[0]["name"]
        # Device health is an upsert-style monitor; it does not change the device credential lifecycle.
        try:
            health_rows=get_list("Offline Sync Device Health",filters={"device_reference":device_id},fields=["name"],limit=1,ignore_permissions=True)
            pending=get_list("Offline Sync Transaction",filters={"device_reference":device_id,"sync_status":["in",["Pending","Validated"]]},fields=["name"],limit=500,ignore_permissions=True)
            health_values={"last_sync_at":_now().isoformat(),"device_status":"Healthy","pending_transaction_count":len(pending),"last_package_version":str(package_version if package_version is not None else package_id),"last_error":None,"health_checked_at":_now().isoformat()}
            devices=get_list("Offline Mobile Device",filters={"device_id":device_id},fields=["name"],limit=1,ignore_permissions=True)
            if devices:
                device_doc=get_doc("Offline Mobile Device",devices[0]["name"],ignore_permissions=True)
                device_doc.last_seen_at=_now().isoformat(); device_doc.save(ignore_permissions=True)
            if health_rows:
                health=get_doc("Offline Sync Device Health",health_rows[0]["name"],ignore_permissions=True)
                for field,value in health_values.items(): setattr(health,field,value)
                health.save(ignore_permissions=True)
            else:
                health=get_doc({"doctype":"Offline Sync Device Health","device_reference":device_id,**health_values})
                health.insert(ignore_permissions=True)
        except Exception as health_exc:
            # Batch summary is durable even if monitoring upsert needs later repair.
            return {"batch_name":batch_name,"health_error":str(health_exc)[:300]}
        return batch_name


def register_framework_adapters():
    """Install adapter registrations for the runtime services, idempotently."""
    from .automation_runtime import register_automation_persistence
    from .integration_event_runtime import register_event_queue_adapter
    from .mobile_sync_execution import register_mobile_sync_adapter
    automation=FrameworkAutomationPersistenceAdapter()
    events=FrameworkIntegrationEventQueueAdapter()
    mobile=FrameworkMobileSyncPersistenceAdapter()
    register_automation_persistence(automation)
    register_event_queue_adapter(events)
    register_mobile_sync_adapter(mobile)
    status={"automation":"Registered","event_queue":"Registered","mobile_sync":"Registered"}
    try:
        from energyone.api_routes import register_event_adapter,register_automation_adapter,register_sync_adapter
        register_event_adapter(events); register_automation_adapter(automation); register_sync_adapter(mobile)
        status["api_registration"]="Registered"
    except Exception as exc:
        status["api_registration"]="Warning: "+str(exc)[:200]
    return status


def recover_stuck_automation_executions(stale_minutes=30,limit=100):
    """Mark stale Running executions failed so queue retries can reclaim them."""
    from velora import get_list, get_doc
    from datetime import timedelta
    cutoff=_now()-timedelta(minutes=max(1,int(stale_minutes)))
    rows=get_list("Operational Automation Execution",filters={"execution_status":"Running"},fields=["name","started_at","idempotency_key"],order_by="started_at asc",limit=max(1,min(int(limit),500)),ignore_permissions=True)
    recovered=0
    for row in rows:
        started=row.get("started_at")
        if not started: continue
        try:
            dt=started if isinstance(started,datetime) else datetime.fromisoformat(str(started).replace("Z","+00:00"))
            if dt.tzinfo is None: dt=dt.replace(tzinfo=timezone.utc)
        except Exception: continue
        if dt>cutoff: continue
        doc=get_doc("Operational Automation Execution",row["name"],ignore_permissions=True)
        doc.execution_status="Failed"; doc.finished_at=_now().isoformat(); doc.error_summary="Recovered stale Running execution; event queue retry may reclaim it."; doc.retry_after=_now().isoformat()
        doc.save(ignore_permissions=True); recovered+=1
    return {"recovered":recovered,"cutoff":cutoff.isoformat()}


def _automation_action_handlers():
    """Safe built-in actions; workflow invocation delegates to Framework workflow engine."""
    from velora import get_doc
    def exception_action(rule,event):
        config=rule.get("action_config") or {}; payload=event.get("payload") or {}
        valid_domains={"Upstream","Drilling","Pipeline","Gas Processing","Refinery","LNG","Marine","Terminal","LPG","Fleet","HSE","Maintenance","Compliance","Telemetry","Other"}
        domain=config.get("exception_domain") or rule.get("trigger_domain") or "Other"
        if domain not in valid_domains: domain="Other"
        severity=config.get("severity") or rule.get("priority") or "Medium"
        if severity=="Normal": severity="Medium"
        if severity not in {"Low","Medium","High","Critical"}: severity="Medium"
        doc=get_doc({"doctype":"Operational Exception Record",
            "exception_title":config.get("exception_title") or rule.get("rule_name") or "Automated operational exception",
            "exception_domain":domain,
            "source_doctype":payload.get("source_doctype"),"source_reference":payload.get("source_reference"),
            "exception_type":config.get("exception_type") or rule.get("trigger_event"),
            "severity":severity,
            "exception_status":"Open","detected_at":_now().isoformat(),
            "operational_facility":config.get("operational_facility") or payload.get("operational_facility"),
            "owner_reference":config.get("owner_reference"),"remarks":config.get("remarks") or rule.get("description")})
        doc.insert(ignore_permissions=True)
        return {"created_doctype":"Operational Exception Record","name":doc.name}
    def followup_action(rule,event):
        config=rule.get("action_config") or {}; payload=event.get("payload") or {}
        task_ref=config.get("task_reference") or f"Automation: {rule.get('rule_name')}"
        doc=get_doc({"doctype":"Field Task Assignment","task_reference":task_ref,
            "assigned_to_reference":config.get("assigned_to_reference"),"facility_reference":config.get("facility_reference") or payload.get("facility_reference"),
            "profile":config.get("profile"),"checklist":config.get("checklist"),
            "scheduled_start":config.get("scheduled_start"),"scheduled_end":config.get("scheduled_end"),
            "priority":config.get("priority") or rule.get("priority") or "Normal","status":"Assigned"})
        doc.insert(ignore_permissions=True)
        return {"created_doctype":"Field Task Assignment","name":doc.name}
    def notification_action(rule,event):
        from velora import new_doc
        config=rule.get("action_config") or {}; payload=event.get("payload") or {}
        user=config.get("user")
        if not user: raise ValueError("Create Notification requires action_config.user")
        priority=config.get("priority") or "Normal"
        if priority=="Critical": priority="Urgent"
        if priority not in {"Low","Normal","High","Urgent"}: priority="Normal"
        log=new_doc("Notification Log",user=user,subject=config.get("subject") or rule.get("rule_name") or "EnergyOne alert",
            message=config.get("message") or rule.get("description") or "Operational automation triggered.",
            ref_doctype=payload.get("source_doctype"),ref_name=payload.get("source_reference"),
            priority=priority,rule=f"EnergyOne:{rule.get('name')}",read=0,delivery_key=rule.get("name"))
        log.insert(ignore_permissions=True)
        return {"notification_log":log.name,"channel":"Framework in-app notification"}
    def workflow_action(rule,event):
        config=rule.get("action_config") or {}; payload=event.get("payload") or {}
        workflow=config.get("workflow") or rule.get("framework_workflow_reference")
        doctype=config.get("doctype") or payload.get("source_doctype")
        name=config.get("document_name") or payload.get("source_reference")
        if not workflow or not doctype or not name: raise ValueError("Workflow action requires workflow, doctype and document_name/source_reference")
        from velora.workflows import start
        return start(workflow,doctype,name)
    return {"Create Operational Exception":exception_action,"Create Follow-up Record":followup_action,"Create Notification":notification_action,"Invoke Framework Workflow":workflow_action}


def initialize_framework_runtime_adapters():
    """Initialize adapters and default handlers; safe to call repeatedly from scheduler."""
    from .automation_runtime import register_automation_action
    from .integration_event_runtime import register_event_handler
    status=register_framework_adapters()
    try: recover_stuck_automation_executions()
    except Exception as exc: status["automation_recovery"]="Warning: "+str(exc)[:200]
    for action,handler in _automation_action_handlers().items(): register_automation_action(action,handler)
    def operational_handler(event):
        from .automation_runtime import process_operational_automation_event
        from velora.db import transaction
        # Framework document action and execution record commit as one unit.
        with transaction():
            result=process_operational_automation_event({"event_type":event["event_type"],"event_key":event["event_key"],"source_doctype":(event.get("payload") or {}).get("source_doctype"),"source_reference":event.get("source_reference"),"payload":event.get("payload") or {}})
            failed=[x for x in result.get("outcomes",[]) if x.get("status")=="Failed"]
            if failed: raise RuntimeError("Automation action failures: "+json.dumps(failed,default=str)[:1500])
            return result
    register_event_handler("Operational Automation Trigger",operational_handler)
    # Also support domain-specific submitted events by one generic handler registration.
    for event_type in ("Operational Meter Reading Submitted","Tank Dip Submitted","HSE Incident Submitted","Maintenance Work Order Submitted","Well Production Report Submitted","Pipeline Operational Log Submitted"):
        register_event_handler(event_type,operational_handler)
    return status
