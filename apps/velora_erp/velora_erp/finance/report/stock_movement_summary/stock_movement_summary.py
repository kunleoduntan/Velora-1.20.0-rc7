"""Shared stock movement analysis; no clinical or industry dependencies."""
from collections import defaultdict
from decimal import Decimal
from velora.reporting import Column, ReportBuilder
from velora_erp.finance.inventory.report_rows import visible_movements


def execute(filters):
    keys = ("item_code", "warehouse", "batch", "serial_number")
    rows = visible_movements(filters, [*keys, "actual_qty", "stock_value_difference"])
    groups = defaultdict(lambda: [Decimal(0), Decimal(0), Decimal(0), Decimal(0), 0])
    for row in rows:
        g = groups[tuple(row[k] or "" for k in keys)]
        q = Decimal(str(row["actual_qty"] or 0)); v = Decimal(str(row["stock_value_difference"] or 0))
        g[0] += max(q, 0); g[1] += max(-q, 0)
        g[2] += max(v, 0); g[3] += max(-v, 0); g[4] += 1
    rb = ReportBuilder("Stock Movement Summary", [Column("item_code", "Item", "Link"), Column("warehouse", "Warehouse", "Link"),
        Column("batch", "Batch"), Column("serial_number", "Serial"), Column("in_qty", "In Qty", "Float"), Column("out_qty", "Out Qty", "Float"),
        Column("net_qty", "Net Qty", "Float"), Column("value_increase", "Value Increase", "Currency"), Column("value_decrease", "Value Decrease", "Currency"),
        Column("net_value", "Net Value Change", "Currency"), Column("records", "Ledger Rows", "Int")])
    for key, g in sorted(groups.items()):
        rb.row(dict(zip(keys, key), in_qty=g[0], out_qty=g[1], net_qty=g[0]-g[1], value_increase=g[2], value_decrease=g[3], net_value=g[2]-g[3], records=g[4]))
    return rb
