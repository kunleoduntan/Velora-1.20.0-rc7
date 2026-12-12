from velora.reporting import Column, ReportBuilder
from velora_erp.finance.inventory.report_rows import visible_movements


def execute(filters):
    from velora import get_count, throw
    # Running balances contain earlier movements, including rows outside the date range.
    if get_count("Stock Ledger Record") != get_count("Stock Ledger Record", ignore_permissions=True):
        throw("Stock Ledger running balances require complete ledger read access. Use Stock Movement Summary for permitted rows.")
    rows = visible_movements(filters, ["posting_date", "item_code", "warehouse", "actual_qty", "qty_after_transaction", "valuation_rate",
                    "stock_value_difference", "stock_value_after_transaction", "voucher_type", "voucher_no", "batch", "serial_number", "creation"])
    rb = ReportBuilder("Stock Ledger", [Column("posting_date", "Date", "Date"), Column("item_code", "Item", "Link"), Column("warehouse", "Warehouse", "Link"),
        Column("in_qty", "In", "Float"), Column("out_qty", "Out", "Float"), Column("balance_qty", "Balance Qty", "Float"), Column("valuation_rate", "Valuation Rate", "Currency"),
        Column("value_change", "Value Change", "Currency"), Column("balance_value", "Balance Value", "Currency"), Column("voucher_type", "Voucher Type"), Column("voucher_no", "Voucher"), Column("batch", "Batch"), Column("serial_number", "Serial")])
    for r in sorted(rows, key=lambda r: (str(r["posting_date"]), str(r.get("creation") or ""))):
        q = float(r["actual_qty"] or 0)
        rb.row({"posting_date": r["posting_date"], "item_code": r["item_code"], "warehouse": r["warehouse"], "in_qty": q if q > 0 else 0, "out_qty": -q if q < 0 else 0,
                "balance_qty": r["qty_after_transaction"], "valuation_rate": r["valuation_rate"], "value_change": r["stock_value_difference"], "balance_value": r["stock_value_after_transaction"],
                "voucher_type": r["voucher_type"], "voucher_no": r["voucher_no"], "batch": r.get("batch") or "", "serial_number": r.get("serial_number") or ""}, links={key:{"doctype":dt,"name":name} for key,dt,name in (("item_code","Inventory Item",r.get("item_code")),("warehouse","Warehouse",r.get("warehouse")),("voucher_no",r.get("voucher_type"),r.get("voucher_no"))) if dt and name and name!="new"})
    return rb
