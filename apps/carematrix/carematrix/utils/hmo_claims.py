"""Claim batches, remittances and the reports around them: the checks a claim must pass before it goes to an HMO, how a batch's status follows its claims,
and the aggregations behind the receivables, denial and turnaround reports. Pure functions: no database."""
from datetime import timedelta

from carematrix.utils import billing_math as bm

HARD, SOFT, WARN = "hard", "soft", "warn"
BUCKETS = ("0-30", "31-60", "61-90", "Over 90")


def claim_issues(c, today, batch_hmo, auths=None):
    """What is wrong with a claim before it is submitted, as [{"sev", "text"}].
    hard: cannot be overridden. soft: a billing officer may approve submitting it anyway, with a reason. warn: shown only.
    c: {"hmo", "status", "diagnosis_code", "policy_number", "total", "filing_deadline", "in_batch", "duplicate_of", "authorization_required", "verified", "items": [{"authorization_code", "service_date"}], "tariff_mismatches": [...]}
    auths: {code: {"valid_from", "valid_to", "status"}} for the approval codes we hold."""
    out, auths = [], auths or {}
    add = lambda sev, text: out.append({"sev": sev, "text": text})  # noqa: E731
    if c.get("status") != "Draft":
        add(HARD, f"The claim is already {c.get('status')}.")
    if c.get("hmo") != batch_hmo:
        add(HARD, f"The claim is for {c.get('hmo')}, not {batch_hmo}.")
    if bm.money(c.get("total")) <= 0:
        add(HARD, "The claim has no amount to claim.")
    if c.get("in_batch"):
        add(HARD, f"The claim is already in batch {c['in_batch']}.")
    if c.get("duplicate_of"):
        add(HARD, f"Invoice {c['duplicate_of']} is already claimed in this batch.")
    if not (c.get("diagnosis_code") or "").strip():
        add(HARD, "No diagnosis code: the HMO will not accept a claim without one.")
    if not (c.get("policy_number") or "").strip():
        add(SOFT, "No policy or enrollee number on the claim.")
    missing = [i for i in c.get("items") or [] if not (i.get("authorization_code") or "").strip()]
    if c.get("authorization_required") and missing:
        add(SOFT, f"{len(missing)} line(s) have no approval code and this HMO requires authorisation.")
    for i in c.get("items") or []:
        code, when = (i.get("authorization_code") or "").strip(), i.get("service_date")
        a = auths.get(code)
        if code and a is None:
            add(WARN, f"Approval code {code} is not among the authorisations on record.")
        elif a and when and ((a.get("valid_to") and str(a["valid_to"])[:10] < str(when)[:10]) or (a.get("valid_from") and str(a["valid_from"])[:10] > str(when)[:10])):
            add(SOFT, f"The service on {str(when)[:10]} falls outside approval {code}'s validity.")
    if c.get("verified") is False:
        add(SOFT, "The enrollee was not verified for this visit.")
    deadline = c.get("filing_deadline")
    if deadline:
        days = (_d(deadline) - _d(today)).days
        if days < 0:
            add(SOFT, f"The HMO's filing deadline ({str(deadline)[:10]}) has passed.")
        elif days <= 7:
            add(WARN, f"Only {days} day(s) left to file with the HMO.")
    for m in c.get("tariff_mismatches") or []:
        add(WARN, f"Tariff: {m}")
    return out


def _d(x):
    from datetime import date, datetime

    if isinstance(x, datetime):
        return x.date()
    if isinstance(x, date):
        return x
    return date.fromisoformat(str(x)[:10])


def summarize(issues):
    """(blocking count, warning count, hard-block?) for one claim's issues."""
    blocking = [i for i in issues if i["sev"] in (HARD, SOFT)]
    return len(blocking), len([i for i in issues if i["sev"] == WARN]), any(i["sev"] == HARD for i in issues)


def item_status_from_claim(claim_status, approved, billed):
    """A batch line's status from its claim's. A claim still awaiting a decision (submitted, acknowledged, under review) is simply 'Included': a line is 'Queried' only when the
    HMO raised a query, which is recorded on the line itself."""
    return {"Paid": "Paid", "Approved": "Approved", "Partially Approved": "Partially Approved", "Denied": "Denied"}.get(claim_status, "Included")


def derive_batch_status(statuses, acknowledged, submitted):
    """A batch's status from its lines' statuses (statuses are the batch items' item_status values)."""
    if not submitted:
        return None
    if statuses and all(s in ("Paid", "Denied") for s in statuses):
        return "Paid"
    if any(s == "Paid" for s in statuses):
        return "Partially Paid"
    if any(s in ("Approved", "Partially Approved", "Denied", "Queried") for s in statuses):
        return "Under Vetting"
    return "Acknowledged" if acknowledged else "Submitted"


def batch_totals(rows):
    """Claimed, approved, refused, paid, still owed for a batch (rows are dicts with claim_amount, vetted_amount, paid_amount, decided, written_off, wht)."""
    claimed = bm.money(sum(r.get("claim_amount") or 0 for r in rows))
    decided = [r for r in rows if r.get("decided")]
    approved = bm.money(sum(r.get("vetted_amount") or 0 for r in decided))
    denied = bm.money(sum((r.get("claim_amount") or 0) - (r.get("vetted_amount") or 0) for r in decided))
    paid = bm.money(sum(r.get("paid_amount") or 0 for r in rows))
    settled = bm.money(sum((r.get("paid_amount") or 0) + (r.get("wht") or 0) + (r.get("written_off") or 0) for r in decided))
    return {"total_claimed": claimed, "total_approved": approved, "total_denied": denied, "total_paid": paid, "total_written_off": bm.money(sum(r.get("written_off") or 0 for r in rows)),
        "total_outstanding": max(0.0, bm.money(approved - settled))}


def reconcile(received, wht_total, items):
    """(cash allocated, tax allocated, disallowed, unallocated cash, problems) for a remittance."""
    cash, tax, dis = (bm.money(sum(i.get(k) or 0 for i in items)) for k in ("amount_paid", "wht_amount", "disallowed_amount"))
    problems = []
    if abs(bm.money(received) - cash) > 0.005:
        problems.append(f"The cash allocated to claims ({cash}) does not equal the amount received ({bm.money(received)}).")
    if abs(bm.money(wht_total) - tax) > 0.005:
        problems.append(f"The tax allocated ({tax}) does not equal the tax withheld ({bm.money(wht_total)}).")
    return cash, tax, dis, bm.money(received) - cash, problems


# ---------------------------------------------------------------- report aggregations
def age_bucket(days):
    return BUCKETS[0] if days <= 30 else BUCKETS[1] if days <= 60 else BUCKETS[2] if days <= 90 else BUCKETS[3]


def aggregate_ageing(rows, today):
    """rows: [{"hmo", "outstanding", "posting_date"}] -> [{"hmo", buckets..., "total"}] sorted by the biggest debtor."""
    out = {}
    for r in rows:
        if (r.get("outstanding") or 0) <= 0:
            continue
        line = out.setdefault(r["hmo"], {"hmo": r["hmo"], **{b: 0.0 for b in BUCKETS}, "total": 0.0})
        line[age_bucket(max((_d(today) - _d(r["posting_date"])).days, 0))] += r["outstanding"]
        line["total"] += r["outstanding"]
    return sorted(({k: (bm.money(v) if isinstance(v, float) else v) for k, v in l.items()} for l in out.values()), key=lambda l: -l["total"])


def aggregate_denials(rows):
    """rows: claims [{"hmo", "category", "billed", "denied"}] -> per HMO and category: claims, amount refused, share of everything billed to that HMO."""
    billed = {}
    for r in rows:
        billed[r["hmo"]] = billed.get(r["hmo"], 0.0) + (r.get("billed") or 0)
    out = {}
    for r in rows:
        if (r.get("denied") or 0) <= 0:
            continue
        k = (r["hmo"], r.get("category") or "Not categorised")
        line = out.setdefault(k, {"hmo": k[0], "category": k[1], "claims": 0, "denied": 0.0})
        line["claims"] += 1
        line["denied"] += r["denied"]
    return sorted(({**l, "denied": bm.money(l["denied"]), "percent_of_billed": round(l["denied"] / billed[l["hmo"]] * 100, 1) if billed.get(l["hmo"]) else 0.0} for l in out.values()), key=lambda l: -l["denied"])


def aggregate_turnaround(rows, sla_hours):
    """rows: authorisations [{"hmo", "status", "turnaround_hours"}] -> per HMO: requests answered, average hours, % within target, % denied."""
    out = {}
    for r in rows:
        if r.get("status") not in ("Approved", "Partially Approved", "Denied") or r.get("turnaround_hours") is None:
            continue
        l = out.setdefault(r["hmo"], {"hmo": r["hmo"], "answered": 0, "hours": 0.0, "within": 0, "denied": 0})
        l["answered"] += 1
        l["hours"] += r["turnaround_hours"]
        l["within"] += 1 if r["turnaround_hours"] <= sla_hours else 0
        l["denied"] += 1 if r["status"] == "Denied" else 0
    return sorted(({"hmo": l["hmo"], "answered": l["answered"], "average_hours": round(l["hours"] / l["answered"], 1), "percent_within_target": round(l["within"] / l["answered"] * 100, 1),
        "percent_denied": round(l["denied"] / l["answered"] * 100, 1)} for l in out.values()), key=lambda l: -l["average_hours"])
