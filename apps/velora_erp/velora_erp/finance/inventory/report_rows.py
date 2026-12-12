"""Permission-aware bounded native stock ledger report reader."""
from velora import get_list, throw, db
from velora.reporting.selection import values


def movement_filters(filters):
    f = filters or {}
    if f.get("from_date") and f.get("to_date") and f["from_date"] > f["to_date"]:
        throw("From Date must not exceed To Date.")
    result = [[key, "in", values(f[key])] for key in ("item_code", "warehouse", "voucher_type", "batch", "serial_number") if f.get(key)]
    for key, op in (("from_date", ">="), ("to_date", "<=")):
        if f.get(key):
            result.append(["posting_date", op, str(f[key])[:10]])
    return result


def visible_movements(filters, fields, maximum=5000):
    result = []
    flt = movement_filters(filters)
    # Framework get_list caps each request at 1,000; use deterministic pages.
    with db.transaction():
        while True:
            page = get_list("Stock Ledger Record", filters=flt, fields=fields,
                            order_by="posting_date asc, creation asc", limit=1000, offset=len(result))
            result.extend(page)
            if len(result) > maximum:
                throw("Too many stock ledger rows. Narrow the report by item, warehouse or dates.")
            if len(page) < 1000:
                return result


def require_complete_read(doctype, fields):
    from velora import get_count, registry
    from velora.permissions import check_permission, field_access
    from velora.exceptions import PermissionDenied
    check_permission(registry.get(doctype), "read")
    if any(field_access(doctype, f) == "hidden" for f in fields):
        raise PermissionDenied(f"Required report fields are not readable on {doctype}.")
    if get_count(doctype) != get_count(doctype, ignore_permissions=True):
        raise PermissionDenied(f"Complete {doctype} read access is required for this report.")


def complete_stock_read():
    require_complete_read("Stock Ledger Record", ("item_code", "warehouse", "batch", "serial_number", "actual_qty", "stock_value_difference", "posting_date"))


def require_child_fields(parent, table_field, child, fields):
    from velora.permissions import field_access, row_policy_sql
    from velora.db.tables import get_table
    from velora.exceptions import PermissionDenied
    from sqlalchemy import select, func
    if field_access(parent, table_field) == "hidden" or any(field_access(child, f)=="hidden" for f in fields):
        raise PermissionDenied(f"Required inventory report table fields are not readable on {parent}.")
    table = get_table(child)
    scope = row_policy_sql(child, "read", table)
    if scope is not None:
        with db.transaction() as c:
            n = c.execute(select(func.count()).select_from(table)).scalar_one()
            visible = c.execute(select(func.count()).select_from(table).where(scope)).scalar_one()
        if n != visible:
            raise PermissionDenied(f"Complete {child} read access is required for this report.")
