"""Permission-checked, read-only stock reconciliation preview. Server posting remains authoritative."""
from velora import get_doc, registry, throw
from velora.db.tables import get_table
from velora.exceptions import PermissionDenied
from velora.permissions import check_permission, field_access, row_policy_sql
from .ledger import get_stock_balance


def readable_balance(item_code, warehouse, batch=None, serial_number=None):
    item = get_doc("Inventory Item", item_code)
    store = get_doc("Warehouse", warehouse)
    for dt,fields in [("Inventory Item",("disabled","is_stock_item","valuation_method","tracking_mode")),("Warehouse",("disabled","is_group"))]:
        if any(field_access(dt,c)=="hidden" for c in fields): raise PermissionDenied("Stock master read permissions are required.")
    if item.disabled or not item.is_stock_item or store.disabled or store.is_group:
        throw("Select an active stock item and leaf warehouse.")
    for dt,record in [("Batch",batch),("Serial Number",serial_number)]:
        if record and any(field_access(dt,c)=="hidden" for c in ("item_code","disabled")):
            raise PermissionDenied("Stock tracking read permissions are required.")
    from .ledger import validate_tracking
    validate_tracking(item, batch, serial_number, warehouse)
    check_permission(registry.get("Stock Ledger Record"), "read")
    t = get_table("Stock Ledger Record")
    if row_policy_sql("Stock Ledger Record", "read", t) is not None:
        raise PermissionDenied("Complete stock ledger access is required for a reconciliation balance; a partial balance is unsafe.")
    if any(field_access("Stock Ledger Record", c) == "hidden" for c in ("item_code", "warehouse", "batch", "serial_number", "actual_qty", "stock_value_difference")):
        raise PermissionDenied("Stock quantity and value read permissions are required.")
    balance = get_stock_balance(item_code, warehouse, batch, serial_number)
    return balance,item


def preview(item_code, warehouse, batch=None, serial_number=None):
    check_permission(registry.get("Stock Reconciliation"), "read")
    balance,item=readable_balance(item_code,warehouse,batch,serial_number)
    return {**{k: str(v) for k,v in balance.items()}, "valuation_method": item.valuation_method or "Moving Average"}
