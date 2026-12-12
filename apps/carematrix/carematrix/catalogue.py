"""Billed lines name real ERP Inventory Items.

A medicine is billed on its stock item (the one linked on the Healthcare Medication). Everything else the hospital charges for (a consultation, a lab test, an
imaging study, a procedure, a bed-day) is a SERVICE item: an ordinary ERP Inventory Item with Is Stock Item off, created here the first time the service is
billed, in the Item Group and Unit chosen in CareMatrix Settings. Nothing is stored as free text, and nothing is invented: the ERP's own item master is the catalogue.
"""
from . import host
from .host import _, cint


def settings():
    group, uom = host.settings_value("service_item_group"), host.settings_value("service_uom")
    if not group or not uom:
        host.throw(_("Choose the Service Item Group and the Service Unit in CareMatrix Settings › Billing before charges can be billed."))
    return group, uom


def service_item(kind, key, name):
    """The ERP service item for a charge (found by its name, created once)."""
    from carematrix import ledger
    if not ledger.integrated():
        return str(key or name or kind)
    group, uom = settings()
    label = ((name or key or kind) or "Service")[:140]
    hit = host.db.get_value("Inventory Item", {"item_name": label, "item_group": group, "is_stock_item": 0, "disabled": 0}, "name")
    if hit:
        return hit
    item = host.get_doc({"doctype": "Inventory Item", "item_name": label, "item_group": group, "stock_uom": uom, "is_stock_item": 0, "tracking_mode": "None"})
    item.insert(ignore_permissions=True)
    return item.name


def item_for(kind, key, name):
    """The Inventory Item a charge is billed on."""
    from carematrix import ledger
    if not ledger.integrated():
        return str(key or name or kind)
    if kind == "Pharmacy" and key:
        linked = host.db.get_value("Healthcare Medication", key, "item_code")
        if linked:
            return linked
    if kind in ("Supply", "Other") and key and host.db.exists("Inventory Item", key):
        return key                              # a consumable bills on its own ERP stock item
    return service_item(kind, key, name)


def details(item_code):
    """(item_group, uom) of an item, for the invoice line."""
    from carematrix import ledger
    if not ledger.integrated(): return (None,None)
    row = host.db.get_value("Inventory Item", item_code, ["item_group", "stock_uom"], as_dict=True) if item_code else None
    return (row.item_group, row.stock_uom) if row else (None, None)
