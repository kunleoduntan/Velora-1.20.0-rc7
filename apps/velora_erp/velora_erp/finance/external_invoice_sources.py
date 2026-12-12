"""Trusted installed-application sales invoice source validators.
No database-supplied module paths; the source DocType owner declares its validator.
The ordinary invoice engine, approval rules and pricing controls still apply.
"""
from importlib import import_module
from sqlalchemy import select
from velora import db, get_doc, throw
from velora.db.tables import get_table
from velora.meta.registry import registry


def validator_for(source_type):
    if not source_type or not registry.exists(source_type):
        return None
    owner = registry.get(source_type).app
    if owner not in registry.apps or owner == 'velora_erp':
        return None
    try:
        hooks = import_module(f'{owner}.hooks')
    except ModuleNotFoundError as exc:
        if exc.name != f'{owner}.hooks':
            raise
        return None
    path = getattr(hooks, 'erp_sales_invoice_sources', {}).get(source_type)
    if not path:
        return None
    if not isinstance(path, str) or not path.startswith(owner + '.'):
        throw('Invalid installed application invoice source validator.')
    module, name = path.rsplit('.', 1)
    return getattr(import_module(module), name)


def validate(doc, validator):
    if not doc.source_document or doc.get('update_stock'):
        throw('External invoices require a source document and cannot issue stock again.')
    if any(l.get('source_document') or l.get('source_doctype') or l.get('source_line') for l in doc.lines or []):
        throw('External invoices cannot mix order or delivery source lines.')
    source = get_doc(doc.source_doctype, doc.source_document, ignore_permissions=True)
    source._lock_and_check()
    if source.docstatus != 1:
        throw('External invoice requires a submitted source document.')
    t = get_table('Sales Invoice')
    q = select(t.c.name).where(t.c.source_doctype == doc.source_doctype,
        t.c.source_document == doc.source_document, t.c.party == doc.party,
        t.c.docstatus != 2)
    if doc.name:
        q = q.where(t.c.name != doc.name)
    if db.conn().execute(q.limit(1)).first():
        throw('An active invoice already exists for this source and customer.')
    validator(doc, source)
