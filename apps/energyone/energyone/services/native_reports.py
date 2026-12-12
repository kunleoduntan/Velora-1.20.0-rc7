"""Adapt existing EnergyOne report controllers to native Velora typed report results."""
from velora.reporting.model import Column, ReportBuilder, ReportResult, COLUMN_TYPES

def adapt_result(title, result):
    if isinstance(result, (ReportBuilder, ReportResult)): return result
    if not isinstance(result, (tuple, list)) or len(result) != 2:
        raise ValueError(f"{title}: expected columns and rows")
    columns, rows = result
    rb = ReportBuilder(title, [Column(c["fieldname"], c.get("label", c["fieldname"]), c.get("fieldtype") if c.get("fieldtype") in COLUMN_TYPES else "Data", c.get("width")) for c in columns])
    for row in rows: rb.row(dict(row))
    return rb.build()
