"""Native source/target lifecycle checks. No automatic posting or cancellation."""
from datetime import datetime, timezone
from sqlalchemy import select
from velora import db, get_doc, throw
from velora.db.tables import get_table
from energyone.services.erp_adapter import DRAFT_TARGETS


def _outbox_for_target(doc):
    if doc.doctype not in DRAFT_TARGETS:
        return None
    table = get_table(doc.doctype)
    q = get_table('ERP Integration Outbox')
    name = doc.name
    seen = set()
    while name:
        if name in seen:
            throw('Cyclic ERP amendment lineage.')
        seen.add(name)
        matches = db.conn().execute(select(q.c.name).where(q.c.target_doctype == doc.doctype, q.c.target_name == name)).scalars().all()
        if len(matches) > 1:
            throw('Ambiguous EnergyOne integration lineage.')
        if matches:
            return get_doc('ERP Integration Outbox', matches[0], ignore_permissions=True)
        # The current document may be in a native before-submit event.
        if name == doc.name:
            name = doc.get('amended_from')
        else:
            name = db.conn().execute(select(table.c.amended_from).where(table.c.name == name)).scalar_one_or_none()
    return None


def _active_descendant(item):
    if not item.target_name:
        return None
    if item.target_doctype not in DRAFT_TARGETS:
        throw('Unknown ERP integration target; review the outbox before cancelling.')
    t = get_table(item.target_doctype)
    name = item.target_name
    seen = set()
    while name:
        if name in seen:
            throw('Cyclic ERP amendment lineage.')
        seen.add(name)
        state = db.conn().execute(select(t.c.docstatus).where(t.c.name == name)).scalar_one_or_none()
        if state in (0, 1):
            return name
        if state is None and not (item.status == "Target Removed" and (item.current_target_name or item.target_name) == name):
            throw("Missing ERP integration target; investigate before cancelling.")
        descendants = db.conn().execute(select(t.c.name).where(t.c.amended_from == name)).scalars().all()
        if len(descendants) > 1:
            throw('Ambiguous ERP amendment lineage; review before cancelling.')
        name = descendants[0] if descendants else None
    return None


def guard_source_cancellation(doc):
    """Caller already holds the operational source lock. Retain all queue evidence."""
    q = get_table('ERP Integration Outbox')
    names = db.conn().execute(select(q.c.name).where(q.c.source_doctype == doc.doctype, q.c.source_name == doc.name).order_by(q.c.name).with_for_update()).scalars().all()
    for name in names:
        item = get_doc('ERP Integration Outbox', name, ignore_permissions=True)
        if _active_descendant(item) or item.status == 'Processing':
            throw('Resolve the active generated ERP voucher before cancelling this operational source.')
        item.update({'status':'Source Cancelled','next_retry_at':None}).save(ignore_permissions=True)


def guard_target_submission(doc):
    item = _outbox_for_target(doc)
    if not item:
        return
    source = get_table(item.source_doctype)
    status = db.conn().execute(select(source.c.docstatus).where(source.c.name == item.source_name).with_for_update()).scalar_one_or_none()
    if status != 1:
        throw('EnergyOne source is no longer submitted. ERP posting is blocked.')


def sync_target_state(doc):
    item = _outbox_for_target(doc)
    if not item:
        return
    # Re-read while locked so a source cancellation cannot overwrite the lifecycle.
    q = get_table('ERP Integration Outbox')
    db.conn().execute(select(q.c.name).where(q.c.name == item.name).with_for_update()).one()
    item.reload()
    if item.status == 'Source Cancelled':
        return
    status = {0:'Target Removed',1:'Posted',2:'Target Cancelled'}[int(doc.docstatus)]
    values = {'status':status,'current_target_name':doc.name,'next_retry_at':None}
    if status == 'Posted':
        values['posted_at'] = datetime.now(timezone.utc)
    item.update(values).save(ignore_permissions=True)
