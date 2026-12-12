from velora import get_list
from velora.reporting import Column, ReportBuilder
from velora_erp.finance.inventory.report_rows import complete_stock_read, require_complete_read, require_child_fields
from velora_erp.finance.inventory.requests import reorder_rows


def execute(filters):
    complete_stock_read()
    require_complete_read("Inventory Item", ("name", "disabled", "is_stock_item", "item_name", "item_group", "reorder_level", "reorder_qty", "maximum_stock_level", "preferred_supplier"))
    require_complete_read("Purchase Order", ("name", "document_status", "lines"))
    require_child_fields("Purchase Order", "lines", "Purchase Order Line", ("name", "item_code", "quantity"))
    require_complete_read("Purchase Receipt", ("name", "lines", "source_document", "source_doctype"))
    require_child_fields("Purchase Receipt", "lines", "Purchase Receipt Line", ("source_line", "source_document", "source_doctype", "quantity"))
    require_complete_read("Material Request", ("name", "request_type", "request_status", "lines"))
    require_child_fields("Material Request", "lines", "Material Request Line", ("item_code", "quantity", "fulfilled_quantity"))
    f = filters or {}
    rb = ReportBuilder("Reorder Status", [Column("item_code", "Item", "Link"), Column("item_name", "Name"), Column("item_group", "Group"),
        Column("on_hand", "On Hand", "Float"), Column("reorder_level", "Reorder Level", "Float"), Column("on_order", "On Order", "Float"), Column("requested", "Requested", "Float"),
        Column("to_order", "Suggested Order", "Float"), Column("preferred_supplier", "Supplier"), Column("status", "Status")])
    for r in reorder_rows(item_group=f.get("item_group") or None, show_all=bool(f.get("show_all"))):
        rb.row(r)
    return rb
