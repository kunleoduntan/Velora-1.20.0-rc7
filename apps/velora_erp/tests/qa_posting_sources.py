"""Persist test-only evidence. Never imported by the application; no engine bypass."""
import json
from velora import db, new_doc, get_doc
from velora.db.tables import get_table
from velora.meta.registry import registry
from velora.meta.spec import DocType
from velora_erp.finance.engine import post_financial_transaction as _post
from sqlalchemy import select

QA_TYPES = {'Test Source', 'Branch Sales', 'Budget Actual', 'Equity Opening', 'Equity Contribution', 'Concurrency Test', 'External Sales Invoice', 'Test'}


def source(doctype, name, evidence=None):
    if doctype not in QA_TYPES:
        raise AssertionError(f'Not a QA source type: {doctype}')
    if not registry.exists(doctype):
        registry._doctypes[doctype] = DocType.from_dict({
            'name': doctype, 'module': 'QA only', 'autoname': 'prompt',
            'is_submittable': True, 'hide_from_menu': True,
            'fields': [{'fieldname': 'evidence', 'fieldtype': 'JSON', 'label': 'Test evidence'}],
            'permissions': []}, app='company')
        with db.transaction() as conn:
            get_table(doctype).create(conn, checkfirst=True)
    table = get_table(doctype)
    with db.transaction() as conn:
        exists = conn.execute(select(table.c.name).where(table.c.name == name)).first()
    if exists:
        return get_doc(doctype, name, ignore_permissions=True)
    doc = new_doc(doctype, name=name, evidence=json.loads(json.dumps(evidence or {}, default=str)))
    doc.insert(ignore_permissions=True)
    doc.submit(ignore_permissions=True)
    return doc


def post_financial_transaction(**payload):
    source(payload['source_doctype'], payload['source_name'], payload)
    return _post(**payload)
