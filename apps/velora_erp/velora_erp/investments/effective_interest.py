"""Positive future cash flow effective-interest calculation, no posting side effects."""
from collections import defaultdict
from decimal import Decimal, localcontext
from .calculations import D, money


def schedule(start, cost, cashflows, *, checkpoints=()):
    cost=D(cost)
    if not cost.is_finite(): raise ValueError("Initial cost must be finite.")
    cost=money(cost)
    if not cost.is_finite() or cost<=0: raise ValueError('Initial cost must be positive.')
    combined=defaultdict(Decimal)
    for day, value in cashflows:
        v=D(value)
        if not v.is_finite(): raise ValueError("Cash flows must be finite.")
        v=money(v)
        if day < start or not v.is_finite() or v<0: raise ValueError('Cash flows must be nonnegative and not precede placement.')
        combined[day]+=v
    upfront=combined.pop(start,Decimal(0))
    opening=cost-upfront
    future=sorted((d,v) for d,v in combined.items() if v>0)
    if opening<=0 or not future: raise ValueError('Positive net initial investment and future cash flows required.')
    with localcontext() as ctx:
        ctx.prec=42
        def pv(rate): return sum((v/(1+rate)**(Decimal((d-start).days)/365) for d,v in future),Decimal(0))
        # Unique root for conventional positive future receipts. Permit negative yield.
        lo,hi=Decimal('-0.999999999999'),Decimal(1)
        if pv(lo)<opening: raise ValueError('Effective rate below supported numerical range.')
        while pv(hi)>opening:
            hi=hi*2+1
            if hi>Decimal('1000000000'): raise ValueError('Effective rate above supported numerical range.')
        for _ in range(180):
            mid=(lo+hi)/2
            if pv(mid)>opening: lo=mid
            else: hi=mid
        rate=(lo+hi)/2
        rows=[dict(date=start,opening=cost,income=Decimal(0),cash=upfront,closing=opening)]
        # Zero-cash checkpoints permit reporting at period boundaries without changing yield.
        dates=dict(future)
        for day in checkpoints:
            if not start <= day <= future[-1][0]: raise ValueError("Checkpoint outside contractual term.")
            if day != start: dates.setdefault(day, Decimal(0))
        future=sorted(dates.items())
        balance=opening; prev=start; exact=opening
        for i,(day,cash) in enumerate(future):
            accrued=exact*((1+rate)**(Decimal((day-prev).days)/365)-1)
            exact+=accrued-cash
            income=money(exact+cash)-balance if i!=len(future)-1 else cash-balance
            closing=balance+income-cash
            rows.append(dict(date=day,opening=balance,income=income,cash=cash,closing=closing))
            balance=closing; prev=day
        return rate,rows


def maturity_only(inv, as_of=None):
    """Supported posting policy: single contractual gross receipt, positive cost,
    nonnegative effective yield. No interim receipts or cash-flow modifications."""
    from .calculations import is_fixed_income
    if not is_fixed_income(inv.investment_class) or inv.measurement != "Amortised cost / Cost" or inv.payment_mode != "At Maturity":
        raise ValueError("Effective-interest posting requires an amortised-cost fixed-income placement payable at maturity.")
    if len(inv.schedule or []) != 1 or inv.schedule[0].due_date != inv.maturity_date:
        raise ValueError("Effective-interest posting requires exactly one contractual maturity receipt.")
    cost = D(inv.principal) + D(inv.acquisition_costs)
    gross = D(inv.schedule[0].gross_interest)
    proceeds = D(inv.principal) + gross
    if not cost.is_finite() or not proceeds.is_finite() or not gross.is_finite() or gross < 0 or proceeds < cost:
        raise ValueError("Negative effective yield or invalid contractual proceeds require a different accounting policy.")
    day = min(max(as_of or inv.maturity_date, inv.start_date), inv.maturity_date)
    rate, rows = schedule(inv.start_date, cost, [(inv.maturity_date, proceeds)], checkpoints=[day])
    return rate, sum((r["income"] for r in rows if r["date"] <= day), Decimal(0))
