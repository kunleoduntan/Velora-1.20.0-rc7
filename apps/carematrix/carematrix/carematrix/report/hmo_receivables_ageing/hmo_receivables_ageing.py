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
    f = {"claim_status": ["in", ["Submitted", "Pending", "Under Review", "Resubmitted", "Approved", "Partially Approved"]]}
    if filters.get("hmo"):
        f["insurance_company"] = filters["hmo"]
    rows = []
    for c in host.get_list("Insurance Claim", filters=f, fields=["insurance_company", "claim_status", "total_billed_amount", "outstanding_amount", "submitted_date", "claim_date"], limit_page_length=0):
        owed = c.outstanding_amount if c.claim_status in ("Approved", "Partially Approved") else c.total_billed_amount
        rows.append({"hmo": c.insurance_company, "outstanding": float(owed or 0), "posting_date": c.submitted_date or c.claim_date})
    cols = [Column("hmo", "HMO", "Link")] + [Column(b, f"{b} days" if b != hc.BUCKETS[-1] else b, "Currency") for b in hc.BUCKETS] + [Column("total", "Total owed", "Currency")]
    rb = ReportBuilder("HMO Receivables Ageing", cols)
    for line in hc.aggregate_ageing(rows, host.nowdate()):
        rb.row(line)
    rb.total("TOTAL")
    return rb.build(filters=[("HMO", _s(filters.get("hmo")))], notes=["A claim awaiting the HMO's decision is owed in full; an approved claim is owed what is still unpaid. Age runs from the date submitted (or claim date)."])
