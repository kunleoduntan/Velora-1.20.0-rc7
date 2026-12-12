"""Source-controlled Receipts and Payments for installed industry applications.

An application that wants ERP cash documents declares, in its own hooks.py, that it opts in and which of its DocTypes may originate one:

    external_cash_source_contract = 1

    erp_receipt_sources = {"Landlord Collection": "myapp.module.validate_receipt"}
    erp_payment_sources = {"Landlord Settlement": "myapp.module.validate_payment"}

The validator is called as validator(doc, source, event) with event "validate", "submit" or "cancel" and must throw to refuse.
ERP never imports an industry application by name, never reads a module path from the database, and the ordinary approval,
posting and period rules still apply. A cash document cannot claim a DocType owned by another application unless that
application registered a validator for it.
"""
from importlib import import_module
from sqlalchemy import select
from velora import db, get_doc, throw
from velora.exceptions import DoesNotExistError
from velora.db.tables import get_table
from velora.meta.registry import registry

HOOK = {"Receipt": "erp_receipt_sources", "Payment": "erp_payment_sources"}
SOURCE_FIELDS = ("source_doctype", "source_document")


def owner_app(source_type, contract="external_cash_source_contract"):
    """The installed non-ERP application that owns this DocType and opted in with `<contract> = 1` in its hooks, else None.
    Applications that never declared the contract (they manage their own cash links) are left completely alone."""
    if not source_type or not registry.exists(source_type):
        return None
    owner = registry.get(source_type).app
    if owner not in registry.apps or owner == "velora_erp":
        return None
    try:
        hooks = import_module(f"{owner}.hooks")
    except ModuleNotFoundError as exc:
        if exc.name != f"{owner}.hooks":
            raise
        return None
    return owner if getattr(hooks, contract, 0) == 1 else None


def validator_for(source_type, direction):
    owner = owner_app(source_type)
    if not owner:
        return None
    try:
        hooks = import_module(f"{owner}.hooks")
    except ModuleNotFoundError as exc:
        if exc.name != f"{owner}.hooks":
            raise
        return None
    path = getattr(hooks, HOOK[direction], {}).get(source_type)
    if not path:
        return None
    if not isinstance(path, str) or not path.startswith(owner + "."):
        throw("Invalid installed application cash source validator.")
    module, name = path.rsplit(".", 1)
    return getattr(import_module(module), name)


def _same(a, b):
    return (a or None) == (b or None)


def validate(doc, direction, event="validate"):
    """Called by Receipt and Payment. Does nothing for documents without an external source."""
    old = getattr(doc, "_old", None) or {}
    for key in SOURCE_FIELDS:                                   # the source of a saved cash document cannot be changed or removed
        if old.get("docstatus") in (0, 1) and owner_app(old.get("source_doctype")) and not _same(getattr(doc, key, None), old.get(key)):
            throw("The originating source of this cash document cannot be changed.")
    if not doc.source_doctype or not owner_app(doc.source_doctype):
        return
    validator = validator_for(doc.source_doctype, direction)
    if not validator:
        throw(f"{doc.source_doctype} is owned by another application that has not registered it as a source of {direction} documents.")
    if not doc.source_document:
        throw("External cash documents require their source document.")
    try:
        source = get_doc(doc.source_doctype, doc.source_document, ignore_permissions=True)
    except DoesNotExistError:
        throw(f"{doc.source_doctype} {doc.source_document} does not exist")
    if event != "cancel":
        source._lock_and_check()
        if source.docstatus != 1:
            throw("An external cash document requires a submitted source document.")
        t = get_table(direction)
        q = select(t.c.name).where(t.c.source_doctype == doc.source_doctype, t.c.source_document == doc.source_document, t.c.docstatus != 2)
        if doc.name:
            q = q.where(t.c.name != doc.name)
        if db.conn().execute(q.limit(1)).first():
            throw(f"An active {direction.lower()} already exists for this source.")
    validator(doc, source, event)
