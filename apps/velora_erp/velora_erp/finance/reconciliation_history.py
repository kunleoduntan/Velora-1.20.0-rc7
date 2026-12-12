"""Persistent daily evidence. No accounting entries or financial balance changes."""
from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal
import hashlib
import json
from uuid import uuid4
from sqlalchemy import select
from velora import db, get_doc, new_doc, throw
from velora.db.tables import get_table
from velora.permissions import get_session
from velora.exceptions import PermissionDenied

SNAPSHOT = 'Financial Control Snapshot'
CASE = 'Financial Control Exception'
LIMIT = 20000
ISSUES = {'Exception', 'Incomplete', 'Review', 'Not covered'}


def require_admin():
    # Snapshots aggregate privileged balances (including payroll). Do not give
    # ordinary report users broader access than the live reconciliation engine.
    if get_session().user != 'Administrator':
        raise PermissionDenied('Financial control history requires Administrator access.')


def normalize(row):
    return {k: str(v) if isinstance(v, Decimal) else v for k, v in row.items()}


def identity(row):
    key = [row.get(k) or '' for k in ('scope','account','basis','source_document','currency')]
    # Missing mappings do not have an account key; retain the source identity.
    if not row.get('account') and row.get('basis') != 'Posting integrity audit':
        key.append((row.get('detail') or '').split(': missing or invalid account mapping')[0])
    return 'FCE-' + hashlib.sha256(json.dumps(key, ensure_ascii=False).encode()).hexdigest()[:32]


def _save_case(doc, new=False):
    doc.flags.trusted_reconciliation = True
    return doc.insert(ignore_permissions=True) if new else doc.save(ignore_permissions=True)


def capture_daily(settings_name):
    return _capture(settings_name, manual=False)


def capture_now():
    """Administrator-requested fresh current-state evidence, even if daily automation is off."""
    require_admin()
    from velora import get_list
    settings = get_list("Finance Settings", fields=["name"], limit=2, ignore_permissions=True)
    if len(settings) != 1:
        throw("Exactly one Finance Settings record is required.")
    return _capture(settings[0]["name"], manual=True)


def _capture(settings_name, *, manual):
    """Capture scheduled or requested evidence; lock the existing settings row.

    PostgreSQL row-lock serialization is used but requires live concurrency
    qualification. The deterministic primary key additionally rejects duplicates.
    """
    require_admin()
    from .reconciliation_monitor import run
    today = date.today()
    name = 'FCS-' + today.isoformat() + ('-' + uuid4().hex[:20] if manual else '')
    with db.transaction() as conn:
        s = get_table('Finance Settings')
        setting = conn.execute(select(s.c.name, s.c.auto_control_reconciliation, s.c.include_posting_integrity).where(s.c.name == settings_name).with_for_update()).first()
        if setting is None:
            if manual: throw("Finance Settings no longer exists.")
            return None
        if not manual and not setting[1]:
            return None
        t = get_table(SNAPSHOT)
        existing = conn.execute(select(t.c.name).where(t.c.name == name)).scalar()
        if existing:
            return get_doc(SNAPSHOT, name, ignore_permissions=True)
        rows = [normalize(r) for r in run()]
        if not rows:
            throw('No reconciliation observations returned; no evidence or case changes saved.')
        if setting[2]:
            from .posting_integrity import audit
            issues=audit()
            rows.append(dict(scope="Other Controls",account=None,basis="Posting integrity audit",source_document="Active posting population",currency=next((r.get("currency") for r in rows if r.get("currency")),None),source_balance=None,gl_balance=None,difference=None,status="Exception" if issues else "Reconciled",detail=f"{len(issues)} structural findings; run Posting Integrity Audit for current details."))
        if len(rows)>LIMIT:
            throw('Reconciliation exceeds 20,000 observations; no partial snapshot or case updates saved.')
        snap = new_doc(SNAPSHOT, snapshot_id=name, scan_date=today, scan_mode="On Demand" if manual else "Scheduled", requested_by=get_session().user, captured_at=datetime.now(timezone.utc).replace(tzinfo=None), currency=next((r.get('currency') for r in rows if r.get('currency')),None), row_count=len(rows), exception_count=sum(r['status']=='Exception' for r in rows), review_count=sum(r['status']=='Review' for r in rows), coverage_gap_count=sum(r['status'] in ('Incomplete','Not covered') for r in rows), reconciled_count=sum(r['status']=='Reconciled' for r in rows), observations=rows)
        snap.flags.trusted_reconciliation=True
        snap.insert(ignore_permissions=True)
        grouped = defaultdict(list)
        for r in rows:
            grouped[identity(r)].append(r)
        cases = get_table(CASE)
        old = conn.execute(select(cases.c.name,cases.c.status).limit(LIMIT+1)).all()
        if len(old)>LIMIT:
            throw('Exception register exceeds safety limit; no partial updates saved.')
        existing_names = {r[0] for r in old}
        for key, observations in grouped.items():
            issues = [r for r in observations if r['status'] in ISSUES]
            if not issues and key not in existing_names:
                continue
            if not issues and not all(r['status']=='Reconciled' for r in observations):
                continue
            representative = (issues or observations)[0]
            fresh = key not in existing_names
            doc = new_doc(CASE, exception_id=key, first_seen=today) if fresh else get_doc(CASE,key,ignore_permissions=True)
            doc.scope=representative['scope']; doc.account=representative.get('account'); doc.basis=representative.get('basis'); doc.source_document=representative.get('source_document')
            doc.last_checked=today; doc.latest_snapshot=name; doc.evidence=observations
            doc.last_result=', '.join(sorted({r['status'] for r in observations}))
            if issues:
                doc.status='Open'; doc.last_seen=today; doc.resolved_on=None
            else:
                if doc.status!='Reconciled': doc.resolved_on=today
                doc.status='Reconciled'
            _save_case(doc,fresh)
        # Missing comparisons are not automatically resolved, even if an
        # account was disabled, remapped, or an adapter stopped producing rows.
        for key,status in old:
            if key not in grouped and status!='Reconciled':
                doc=get_doc(CASE,key,ignore_permissions=True)
                doc.status='Not Observed'; doc.last_checked=today
                _save_case(doc)
        return snap


def summary():
    """Only metadata/counts; detailed evidence stays in native permission-checked reports."""
    require_admin()
    from sqlalchemy import func
    t = get_table(SNAPSHOT); c = get_table(CASE)
    fields = ('name','scan_date','captured_at','scan_mode','requested_by','row_count','exception_count','review_count','coverage_gap_count','reconciled_count')
    with db.transaction() as conn:
        latest = conn.execute(select(*(t.c[f] for f in fields)).order_by(t.c.captured_at.desc(),t.c.name.desc()).limit(1)).mappings().first()
        cases = dict(conn.execute(select(c.c.status,func.count()).group_by(c.c.status)).all())
    return {'latest': dict(latest) if latest else None, 'cases': cases}
