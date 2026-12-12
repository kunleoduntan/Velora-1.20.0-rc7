"""EnergyOne scheduler runtime (Batch 45 base + Batch 48 adapter integration)."""
from datetime import datetime, timezone
from threading import Lock

ALLOWED_JOB_TYPES = {"Operational Automation", "KPI Recalculation", "Integration Health Check", "Offline Sync Reconciliation", "Report Generation"}
ALLOWED_STATUSES = {"Queued", "Running", "Succeeded", "Failed", "Cancelled", "Skipped"}

_lock = Lock()
_registered_handlers = {}
_persistence_adapter = None

def register_handler(job_type, handler):
    if job_type not in ALLOWED_JOB_TYPES or not callable(handler):
        raise ValueError("Only allowlisted job types with callable handlers can be registered")
    _registered_handlers[job_type] = handler

def register_persistence_adapter(adapter):
    global _persistence_adapter
    required = ("list_due_schedules", "active_counts", "claim", "mark_succeeded", "mark_failed")
    if not all(callable(getattr(adapter, name, None)) for name in required):
        raise ValueError("Persistence adapter does not implement the scheduler contract")
    _persistence_adapter = adapter

def validate_schedule(schedule):
    errors=[]
    if not schedule.get("enabled", True): return True, []
    if schedule.get("job_type") not in ALLOWED_JOB_TYPES: errors.append("unsupported job type")
    if not schedule.get("schedule_key"): errors.append("schedule key required")
    if not schedule.get("next_run_at"): errors.append("next run timestamp required")
    interval=schedule.get("interval_seconds")
    if schedule.get("schedule_type") == "Interval" and (not isinstance(interval,int) or interval < 60): errors.append("interval must be an integer of at least 60 seconds")
    if schedule.get("max_concurrent_runs",1) < 1: errors.append("max concurrent runs must be positive")
    return not errors, errors

def is_due(schedule, now):
    if not schedule.get("enabled",True): return False
    ok,_=validate_schedule(schedule)
    if not ok: return False
    try: due=datetime.fromisoformat(schedule["next_run_at"].replace("Z","+00:00"))
    except Exception: return False
    if due.tzinfo is None: due=due.replace(tzinfo=timezone.utc)
    current=now if now.tzinfo else now.replace(tzinfo=timezone.utc)
    return due <= current

def execution_idempotency_key(schedule_key, scheduled_for):
    return f"energyone-schedule:{schedule_key}:{scheduled_for}"

def claim_due_schedules(schedules, now, active_counts=None):
    active_counts=active_counts or {}; claimed=[]
    for s in schedules:
        if not is_due(s,now): continue
        cap=s.get("max_concurrent_runs",1)
        if active_counts.get(s.get("schedule_key"),0)>=cap: continue
        key=execution_idempotency_key(s.get("schedule_key"),s.get("next_run_at"))
        claimed.append({"schedule_key":s["schedule_key"],"job_type":s["job_type"],"scheduled_for":s["next_run_at"],"idempotency_key":key,"attempt":1,"status":"Queued"})
    return claimed

def validate_execution_transition(current, target):
    allowed={"Queued":{"Running","Cancelled","Skipped"},"Running":{"Succeeded","Failed","Cancelled"},"Failed":{"Queued","Cancelled"},"Succeeded":set(),"Cancelled":set(),"Skipped":set()}
    return target in allowed.get(current,set())

def retry_delay(policy, attempt):
    attempt=max(1,int(attempt)); base=max(0,int(policy.get("base_delay_seconds",60))); cap=max(base,int(policy.get("max_delay_seconds",3600)))
    mode=policy.get("backoff_type","Exponential")
    if mode=="Fixed": delay=base
    elif mode=="Linear": delay=base*attempt
    else: delay=base*(2**(attempt-1))
    return min(delay,cap)

def run_scheduler_tick(persistence=None, handlers=None, now=None):
    """Run one tick with adapter/handler injection. Uses process lock and persistence claims for idempotency."""
    persistence = persistence or _persistence_adapter
    handlers = handlers or _registered_handlers
    if persistence is None or not handlers:
        return {"status":"No Runtime Adapter","claimed":0,"dispatched":0}
    current=now or datetime.now(timezone.utc)
    if not _lock.acquire(blocking=False):
        return {"status":"Already Running","claimed":0,"dispatched":0}
    try:
        schedules=persistence.list_due_schedules(now=current)
        claims=claim_due_schedules(schedules,current,persistence.active_counts())
        dispatched=0; errors=[]; claimed_count=0
        for claim in claims:
            handler=handlers.get(claim["job_type"])
            if handler is None:
                errors.append(claim["job_type"]+": no allowlisted handler")
                continue
            claimed_this = False
            try:
                if persistence.claim(claim) is False:
                    continue
                claimed_this = True
                claimed_count += 1
                handler(claim)
                persistence.mark_succeeded(claim["idempotency_key"])
                dispatched+=1
            except Exception as exc:
                if claimed_this:
                    try: persistence.mark_failed(claim["idempotency_key"],str(exc))
                    except Exception as persist_exc: errors.append("Failure persistence error: "+str(persist_exc))
                errors.append(str(exc))
        return {"status":"Completed" if not errors else "Completed with Errors","claimed":claimed_count,"dispatched":dispatched,"errors":errors}
    finally:
        _lock.release()

class FrameworkDocumentPersistenceAdapter:
    """Persistent adapter using Velora's Document API and DB transaction layer."""
    def __init__(self):
        from velora.db import transaction
        from velora.db.tables import get_table
        from sqlalchemy import select
        from velora.document import get_doc
        self._transaction=transaction; self._get_table=get_table; self._select=select; self._get_doc=get_doc

    def list_due_schedules(self, now=None):
        from velora.meta.registry import registry
        meta=registry.get("Runtime Job Monitor")
        t=self._get_table("Runtime Job Monitor")
        due=[]
        with self._transaction() as conn:
            rows=conn.execute(self._select(t).where(t.c.next_run_at.is_not(None))).mappings().all()
            for row in rows:
                d=dict(row)
                d["schedule_key"]=d.get("job_key")
                d["enabled"]=d.get("health_status") != "Disabled"
                d["next_run_at"]=d.get("next_run_at")
                d["schedule_type"]="Interval"
                d["interval_seconds"]=max(60,int(d.get("interval_seconds") or 3600))
                d["max_concurrent_runs"]=1
                if d.get("next_run_at") and is_due(d,now or datetime.now(timezone.utc)):
                    due.append(d)
        return due

    def active_counts(self):
        t=self._get_table("Runtime Job Monitor")
        with self._transaction() as conn:
            rows=conn.execute(self._select(t.c.job_key,t.c.active_run_count)).all()
        return {str(k):int(v or 0) for k,v in rows}

    def _monitor_name(self, job_key):
        from velora.db import transaction
        from velora.db.tables import get_table
        from sqlalchemy import select
        t=get_table("Runtime Job Monitor")
        with transaction() as conn:
            row=conn.execute(select(t.c.name).where(t.c.job_key==job_key).limit(1)).first()
        return row[0] if row else None

    def claim(self, claim):
        from velora.document import get_doc
        from velora.db import transaction
        from velora.db.tables import get_table
        from sqlalchemy import select
        t=get_table("Runtime Job Dispatch")
        with transaction() as conn:
            exists=conn.execute(select(t.c.name).where(t.c.idempotency_key==claim["idempotency_key"])).first()
            if exists:
                return False
        monitor_name=self._monitor_name(claim["schedule_key"])
        if not monitor_name:
            return False
        doc=get_doc({"doctype":"Runtime Job Dispatch","dispatch_key":claim["idempotency_key"],"job_type":claim["job_type"],"scheduled_for":claim["scheduled_for"],"dispatch_status":"Claimed","idempotency_key":claim["idempotency_key"],"worker_reference":monitor_name,"claimed_at":datetime.now(timezone.utc).isoformat()})
        doc.insert(ignore_permissions=True)
        monitor=self._get_doc("Runtime Job Monitor",monitor_name,ignore_permissions=True)
        monitor.active_run_count=int(monitor.active_run_count or 0)+1
        monitor.status="Running"
        monitor.save(ignore_permissions=True)
        return True

    def mark_succeeded(self, key):
        self._finish(key,"Dispatched",None)

    def mark_failed(self, key, detail):
        self._finish(key,"Failed",detail)

    def _finish(self,key,status,detail):
        from velora.db import transaction
        from velora.db.tables import get_table
        from sqlalchemy import select
        t=get_table("Runtime Job Dispatch")
        with transaction() as conn:
            row=conn.execute(select(t.c.name).where(t.c.idempotency_key==key)).first()
        if not row: return
        d=self._get_doc("Runtime Job Dispatch",row[0],ignore_permissions=True)
        d.dispatch_status=status; d.dispatched_at=datetime.now(timezone.utc).isoformat(); d.failure_detail=detail
        d.save(ignore_permissions=True)
        monitor=self._get_doc("Runtime Job Monitor",d.worker_reference,ignore_permissions=True)
        monitor.active_run_count=max(0,int(monitor.active_run_count or 0)-1)
        monitor.status="Failed" if status=="Failed" else "Succeeded"
        monitor.last_run_at=datetime.now(timezone.utc).isoformat()
        monitor.last_error=detail
        monitor.failure_count=int(monitor.failure_count or 0)+(1 if status=="Failed" else 0)
        monitor.save(ignore_permissions=True)

def run_framework_scheduler_tick(now=None):
    adapter=_persistence_adapter
    if adapter is None:
        try: adapter=FrameworkDocumentPersistenceAdapter()
        except Exception: return {"status":"No Runtime Adapter","claimed":0,"dispatched":0}
    return run_scheduler_tick(adapter,_registered_handlers,now)
