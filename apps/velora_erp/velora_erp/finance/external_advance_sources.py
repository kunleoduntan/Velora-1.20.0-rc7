"""Ownership of customer advances that an industry application created (for example a tenant security deposit).

An application opts in and registers who may use such an advance in its own hooks.py:

    external_advance_source_contract = 1
    erp_advance_sources = {"Security Deposit": "myapp.module.validate_advance_use"}

validator(receipt, action, doc, invoice=None) is called with action "apply" (an Unapplied Settlement against a Sales Invoice)
or "refund" (a Customer Refund Payment) and must throw to refuse. An advance whose source DocType is owned by another
application and has no registered validator cannot be applied or refunded at all (fail closed). Advances with no external
source are untouched, so ERP behaves exactly as before when no industry application is installed.
"""
from importlib import import_module
from velora import throw
from velora_erp.finance.external_cash_sources import owner_app as _owner


def owner_app(source_type):
    return _owner(source_type, "external_advance_source_contract")


def validator_for(source_type):
    owner = owner_app(source_type)
    if not owner:
        return None
    try:
        hooks = import_module(f"{owner}.hooks")
    except ModuleNotFoundError as exc:
        if exc.name != f"{owner}.hooks":
            raise
        return None
    path = getattr(hooks, "erp_advance_sources", {}).get(source_type)
    if not path:
        return None
    if not isinstance(path, str) or not path.startswith(owner + "."):
        throw("Invalid installed application advance validator.")
    module, name = path.rsplit(".", 1)
    return getattr(import_module(module), name)


def check_use(receipt, action, doc, invoice=None):
    source_type = getattr(receipt, "source_doctype", None)
    if not source_type:
        return
    from velora.meta.registry import registry
    if not registry.exists(source_type):
        throw("The advance source document type is unavailable; reconcile it before use.")
    if not owner_app(source_type):
        return
    validator = validator_for(source_type)
    if not validator:
        throw(f"This advance belongs to {source_type}, whose application has not registered how it may be applied or refunded.")
    validator(receipt, action, doc, invoice)


_CLAIM_FIELDS = {}


def _claim_field_names(meta):
    """Receipt-claim field names of a DocType, worked out once.

    This hook runs on every validate of every document, so the field scan is cached per DocType.
    The cache entry holds the meta object itself and is dropped when the DocType is reloaded.
    """
    cached = _CLAIM_FIELDS.get(meta.name)
    if cached and cached[0] is meta:
        return cached[1]
    names = tuple(f.fieldname for f in meta.value_fields if f.fieldname in ('erp_receipt', 'receipt')
                  or (f.fieldtype == 'Link' and f.options == 'Receipt'))
    _CLAIM_FIELDS[meta.name] = (meta, names)
    return names


def guard_legacy_receipt_claim(doc):
    """Reject cross-app writes claiming a source-owned advance via legacy receipt fields.

    The common receipt fields are Data in some legacy apps, not Link fields.
    Ordinary ERP receipts, unowned legacy advances and same-owner references are unchanged.
    ERP applications/refunds are validated separately by check_use. No industry app imports.
    """
    from sqlalchemy import select
    from velora import db
    from velora.db.tables import get_table
    from velora.meta.registry import registry

    meta = doc.meta
    claimant = meta.app
    if claimant not in registry.apps or claimant == 'velora_erp':
        return
    names = _claim_field_names(meta)
    if not names or not registry.exists('Receipt'):
        return
    table = get_table('Receipt')
    for fieldname in names:
        ref = getattr(doc, fieldname, None)
        if not ref:
            continue
        row = db.conn().execute(select(table.c.purpose, table.c.source_doctype).where(
            table.c.name == ref).with_for_update()).first()
        if not row or row.purpose != 'Customer Advance' or not row.source_doctype:
            continue
        owner = owner_app(row.source_doctype)
        if owner and owner != claimant:
            throw('This customer advance belongs to another application and cannot be claimed by this document.')
        if not registry.exists(row.source_doctype):
            throw('This customer advance has an unavailable originating document type; reconcile it before use.')
