from velora.reporting import Column, ReportBuilder
from velora_erp.finance.inventory.report_rows import complete_stock_read, require_complete_read, require_child_fields
from velora_erp.finance.inventory.reservations import availability_rows


def execute(filters):
    complete_stock_read()
    require_complete_read("Stock Reservation", ("item_code", "warehouse", "status", "reserved_until", "quantity", "consumed_quantity"))
    f = filters or {}
    rb = ReportBuilder("Stock Availability", [Column("item_code", "Item", "Link"), Column("warehouse", "Warehouse", "Link"), Column("on_hand", "On Hand", "Float"),
        Column("reserved", "Reserved", "Float"), Column("available", "Available", "Float")])
    for r in availability_rows(f.get("warehouse") or None, f.get("item_code") or None):
        rb.row(r)
    return rb
