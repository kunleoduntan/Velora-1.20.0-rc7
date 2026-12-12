"""The arithmetic of hospital billing, as pure functions (no database, no Frappe), so it can be tested exhaustively.

Money rules that hold everywhere here:
  * Amounts are rounded to 2 places and a split ALWAYS adds back to the whole: the insurer's share plus the patient's share equals the line, to the kobo.
  * A line is never charged less than zero, and a discount never exceeds the line.
"""
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

CATEGORIES = ("Consultation", "Laboratory", "Radiology", "Pharmacy", "Procedure", "Room", "Package", "Other")


def money(value):
    """Round half up to 2 places, the way cashiers expect (Python's round() rounds half to even)."""
    return float(Decimal(str(value or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def line_net(qty, rate, discount_percentage=0, discount_amount=0):
    """(gross, discount, net) for one line. A percentage discount is taken first, then any fixed amount; neither can push the line below zero."""
    gross = money(Decimal(str(qty or 0)) * Decimal(str(rate or 0)))
    discount = money(Decimal(str(gross)) * Decimal(str(discount_percentage or 0)) / 100) + money(discount_amount)
    discount = min(max(discount, 0.0), gross)
    return gross, money(discount), money(gross - discount)


def discount_needs_approval(discount_total, gross_total, limit_percentage):
    """True when the invoice-wide discount is above the limit a cashier may give alone."""
    if not gross_total:
        return False
    return (discount_total / gross_total * 100) > float(limit_percentage or 0) + 1e-9


def split_lines(lines, policy=None, *, service_date=None, emergency=False, has_authorization=False):
    """Share each line between the insurer and the patient.

    lines:  [{"net": 1000.0, "tax": 75.0, "category": "Laboratory", "requires_authorization": False}]
    policy: None (self-pay) or {"coverage_percentage": 80, "copay_percentage": 10, "excluded_categories": {...}, "remaining_benefit": 50000 or None (no cap),
            "category_remaining": remaining limit for this bill's category (or None), "category_name": "inpatient", "auth_remaining": {cap_key: amount the HMO authorised and has not been used},
            (a line may carry "plan_excluded": reason, "authorized": True, "auth_cap_key": key, "copay_override": percent),
            "kind_remaining": {"Pharmacy": remaining pharmacy limit}, "waiting_ends": date or None, "preauthorization_required": False}

    The insurer pays: line * coverage% * (1 - copay%), where copay% is the patient's co-payment on the covered part. For each line the reason it is not covered is returned.
    Waiting periods do not apply to emergencies. A service that needs authorisation is the patient's until an authorisation number is on the invoice.
    The insurer's total can never exceed the remaining annual benefit, the bill's category limit, or the limit for that kind of service.
    Returns [{"insurer": x, "patient": y, "copay": z, "reason": ""}] with insurer + patient == net + tax for every line.
    """
    def _cap(v):
        return None if v in (None, "") else float(v)

    out = []
    overall = None if policy is None else _cap(policy.get("remaining_benefit"))
    category = None if policy is None else _cap(policy.get("category_remaining"))
    category_name = "" if policy is None else (policy.get("category_name") or "category")
    kinds = {} if policy is None else {k: _cap(v) for k, v in (policy.get("kind_remaining") or {}).items() if _cap(v) is not None}
    auth_rem = {} if policy is None else {k: _cap(v) for k, v in (policy.get("auth_remaining") or {}).items() if _cap(v) is not None}
    for ln in lines:
        whole = money(ln["net"] + ln.get("tax", 0))
        res = {"insurer": 0.0, "patient": whole, "copay": 0.0, "reason": ""}
        if policy is None:
            res["reason"] = "No insurance"
        elif ln["category"] in (policy.get("excluded_categories") or ()):
            res["reason"] = f"{ln['category']} is excluded by the policy"
        elif ln.get("capitated"):
            res["reason"] = ""  # paid for by capitation: the HMO is not billed per item, and what the patient owes (their co-payment) is already the whole line
        elif ln.get("plan_excluded"):
            res["reason"] = ln["plan_excluded"]  # the HMO plan excludes this particular service or medicine
        elif policy.get("waiting_ends") and service_date and not emergency and service_date < policy["waiting_ends"]:
            res["reason"] = "Within the policy's waiting period"
        elif (ln.get("requires_authorization") or policy.get("preauthorization_required")) and not (has_authorization or ln.get("authorized")):
            res["reason"] = "Needs an authorisation number"
        elif whole <= 0:
            res["reason"] = ""
        else:
            covered = money(whole * float(policy.get("coverage_percentage") or 0) / 100)
            copay_pct = ln["copay_override"] if ln.get("copay_override") not in (None, "") else policy.get("copay_percentage")  # a plan rule may set its own co-pay for a service
            copay = money(covered * float(copay_pct or 0) / 100)
            insurer = money(covered - copay)
            # the tightest limit binds: this kind of service, this category of bill, or the overall annual benefit
            cap_keys = ln.get("auth_cap_keys") or ([ln["auth_cap_key"]] if ln.get("auth_cap_key") else [])
            caps = [(kinds[ln["category"]], f"{ln['category'].lower()} limit") if ln["category"] in kinds else None, (category, f"{category_name} limit") if category is not None else None,
                (overall, "annual benefit") if overall is not None else None] + [(auth_rem[k], "authorised amount" if not k.startswith("limit|") else "plan limit for this service") for k in cap_keys if k in auth_rem]
            caps = [c for c in caps if c is not None]
            if caps:
                limit, name = min(caps, key=lambda c: c[0])
                if insurer > limit + 1e-9:
                    res["reason"] = f"{name.capitalize()} reached" if limit <= 0 else f"Capped at the remaining {name}"
                insurer = min(insurer, max(limit, 0.0))
                if ln["category"] in kinds:
                    kinds[ln["category"]] = money(kinds[ln["category"]] - insurer)
                if category is not None:
                    category = money(category - insurer)
                if overall is not None:
                    overall = money(overall - insurer)
                for k in cap_keys:
                    if k in auth_rem:
                        auth_rem[k] = money(auth_rem[k] - insurer)
            res["insurer"], res["copay"], res["patient"] = insurer, money(copay), money(whole - insurer)
        out.append(res)
    return out


def share_lines(lines, shares, side):
    """Lines for one Sales Invoice (side 'insurer' or 'patient'): each line at its share of the amount.

    A Sales Invoice line is quantity x rate in whole kobo, so a share is not always representable (100.00 over 3 units). Where it is not, the line is split into two exact lines:
    (qty - 1) units at the rate rounded down, and one unit carrying the remainder. A fractional quantity becomes one unit at the exact share, with the quantity in the description.
    The lines therefore add up to the shares EXACTLY, never by 'close enough'."""
    from math import floor

    rows = []
    for ln, sh in zip(lines, shares):
        amount = money(sh[side])
        if amount <= 0:
            continue
        qty = float(ln.get("qty") or 1)
        rate = money(amount / qty)
        if Decimal(str(rate)) * Decimal(str(qty)) == Decimal(str(amount)):  # exact, so the result never depends on anyone's rounding setting
            rows.append({**ln, "qty": qty, "rate": rate})
        elif qty == int(qty) and qty > 1:
            floor_rate = floor(amount / qty * 100) / 100
            rest = money(amount - money(floor_rate * (qty - 1)))
            rows.append({**ln, "qty": qty - 1, "rate": money(floor_rate)})
            rows.append({**ln, "qty": 1.0, "rate": rest})
        else:
            rows.append({**ln, "qty": 1.0, "rate": amount, "description": f"{ln.get('description') or ln.get('item_name') or ''} (x{qty:g})".strip()})
    return rows


def claim_deadline(service_date, filing_days):
    """The last day a claim can be filed (None when the insurer sets no limit)."""
    return service_date + timedelta(days=int(filing_days)) if (service_date and filing_days) else None


def settle_claim(billed, approved, paid):
    """(denied, shortfall, outstanding, status) for a claim.
    denied = billed - approved (what the insurer refused); shortfall = approved - paid (agreed but not yet received); outstanding = billed - approved-or-paid sums still to collect."""
    billed, approved, paid = money(billed), money(approved), money(paid)
    denied = money(max(billed - approved, 0))
    shortfall = money(max(approved - paid, 0))
    status = "Denied" if approved <= 0 else "Approved" if approved >= billed else "Partially Approved"
    return denied, shortfall, money(max(approved - paid, 0)), status


def package_value(lines, package_rate):
    """(standard_value, savings, discount_percentage) of a package priced at package_rate."""
    standard = money(sum(float(l.get("qty") or 1) * float(l.get("rate") or 0) for l in lines))
    savings = money(standard - float(package_rate or 0))
    return standard, savings, (round(savings / standard * 100, 2) if standard else 0.0)


def procedure_price(base_cost, consumable_cost, equipment_cost, markup_percent):
    """(total_cost, recommended_price)."""
    total = money(sum(float(x or 0) for x in (base_cost, consumable_cost, equipment_cost)))
    return total, money(total * (1 + float(markup_percent or 0) / 100))


def room_nights(start, end):
    """Chargeable nights for a stay: each started 24 hours counts, minimum one (a bed used at all is a night)."""
    from math import ceil

    hours = (end - start).total_seconds() / 3600
    return max(1, ceil(hours / 24 - 1e-9))


def deposit_required(base_amount, *, emergency=False, insured=False, coverage_percentage=0, authorized=False, enabled=True):
    """How much deposit to ask for.

    An emergency is never asked for money first. A patient whose insurer has authorised the admission is asked only for their own share of the usual deposit
    (the part the insurer will not pay); an insured patient with no authorisation yet pays the full deposit, as it is not certain the insurer will pay."""
    if not enabled or emergency or float(base_amount or 0) <= 0:
        return 0.0
    if insured and authorized:
        return money(float(base_amount) * (100 - float(coverage_percentage or 0)) / 100)
    return money(base_amount)


def deposit_status(required, paid, waived=False):
    """'Not Required', 'Waived', 'Paid' or 'Outstanding'."""
    if float(required or 0) <= 0:
        return "Not Required"
    if waived:
        return "Waived"
    return "Paid" if money(paid) + 0.005 >= money(required) else "Outstanding"


def room_accrual(nights_now, billed_before):
    """Nights still to put on the open bill: what the stay has run up minus what earlier (issued) bills already took. Never negative."""
    return max(0, int(nights_now) - int(billed_before))


def interim_due(last_billed, today, every_days):
    """True when an admitted patient is due an interim bill (every_days of 0 switches interim billing off)."""
    return bool(every_days) and (today - last_billed).days >= int(every_days)


def allocate_refund(advances, amount):
    """Take a refund from advance payments oldest first. advances: [(name, unallocated)] oldest first -> ([(name, taken)], shortfall)."""
    remaining, taken = money(amount), []
    for name, free in advances:
        if remaining <= 0:
            break
        part = min(money(free), remaining)
        if part > 0:
            taken.append((name, part))
            remaining = money(remaining - part)
    return taken, remaining
