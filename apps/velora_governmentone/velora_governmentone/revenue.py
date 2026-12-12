"""Exact allocation of positive planning estimates to 12 fiscal months."""
from decimal import Decimal, ROUND_FLOOR, InvalidOperation

def monthly_amounts(total, shares):
    try:
        v=Decimal(str(total)); weights=[Decimal(str(x)) for x in shares]
        if not v.is_finite() or v<=0 or v!=v.quantize(Decimal('.01')): raise ValueError('Positive two-decimal estimate required.')
        if len(weights)!=12 or any(not x.is_finite() or x<0 for x in weights) or sum(weights)!=100: raise ValueError('Twelve nonnegative monthly weights must total 100.')
        cents=int(v*100); exact=[Decimal(cents)*w/100 for w in weights]
        base=[int(x.to_integral_value(rounding=ROUND_FLOOR)) for x in exact]
        order=sorted(range(12),key=lambda i:(-(exact[i]-base[i]),i))
        for i in order[:cents-sum(base)]: base[i]+=1
        return tuple(Decimal(x)/100 for x in base)
    except InvalidOperation as exc: raise ValueError('Invalid estimate or monthly weight.') from exc
