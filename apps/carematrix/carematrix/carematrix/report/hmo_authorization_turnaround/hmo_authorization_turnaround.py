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
    f = {"status": ["in", ["Approved", "Partially Approved", "Denied"]]}
    if filters.get("hmo"):
        f["hmo"] = filters["hmo"]
    _range(filters, "requested_on", f)
    rows = host.get_list("HMO Authorization", filters=f, fields=["hmo", "status", "turnaround_hours"], limit_page_length=0)
    sla = float(billing.cfg("hmo_authorization_sla_hours", 24))
    rb = ReportBuilder("HMO Authorization Turnaround", [Column("hmo", "HMO", "Link"), Column("answered", "Answered", "Int"), Column("average_hours", "Average hours", "Float"),
                       Column("percent_within_target", "% within target", "Percent", total="none"), Column("percent_denied", "% denied", "Percent", total="none")])
    for line in hc.aggregate_turnaround([dict(r) for r in rows], sla):
        rb.row(line)
    return rb.build(filters=[("HMO", _s(filters.get("hmo"))), ("From", _s(filters.get("from_date"))), ("To", _s(filters.get("to_date")))],
                    notes=[f"Target: an answer within {sla:g} hours (CareMatrix Settings). Requests not yet answered are not counted."])
