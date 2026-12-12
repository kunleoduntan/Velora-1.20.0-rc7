from velora.reporting import Column, ReportBuilder

from carematrix import host
from carematrix.utils import billing, hmo_claims as hc


def _s(v):
    return "All" if v in (None, "") else v


def _range(filters, field, f):
    a, b = filters.get("from_date"), filters.get("to_date")
    if a and b:
        f[field] = ["between", [a, b]]
    elif a:
        f[field] = [">=", a]
    elif b:
        f[field] = ["<=", b]


def execute(filters=None):
    filters = filters or {}
    f = {"claim_status": ["in", ["Denied", "Partially Approved", "Approved", "Paid"]]}
    if filters.get("hmo"):
        f["insurance_company"] = filters["hmo"]
    _range(filters, "claim_date", f)
    categories = {r.name: r.category for r in (host.get_list("HMO Denial Reason", fields=["name", "category"], limit_page_length=0) if host.has_permission("HMO Denial Reason", "read") else [])}
    claims = host.get_list("Insurance Claim", filters=f, fields=["insurance_company", "denial_reason_link", "total_billed_amount", "total_denied_amount"], limit_page_length=0)
    rows = [{"hmo": c.insurance_company, "category": categories.get(c.denial_reason_link), "billed": float(c.total_billed_amount or 0), "denied": float(c.total_denied_amount or 0)} for c in claims]
    rb = ReportBuilder("HMO Denial Analysis", [Column("hmo", "HMO", "Link"), Column("category", "Denial category"), Column("claims", "Claims", "Int"),
                       Column("denied", "Amount refused", "Currency"), Column("percent_of_billed", "% of billed to this HMO", "Percent", total="none")])
    for line in hc.aggregate_denials(rows):
        rb.row(line)
    rb.total("TOTAL")
    return rb.build(filters=[("HMO", _s(filters.get("hmo"))), ("From", _s(filters.get("from_date"))), ("To", _s(filters.get("to_date")))])
