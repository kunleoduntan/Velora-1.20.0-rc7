"""Read-only IFRS 9 measurement primitives. No posting or approval authority.
Amounts must come from independently supported contractual/expected cash flows.
"""
from datetime import date
from decimal import Decimal, localcontext, ROUND_HALF_UP


def _number(value):
    n = Decimal(str(value))
    if not n.is_finite():
        raise ValueError('Non-finite measurement input.')
    return n


def _money(value):
    return value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def present_value(as_of, rate, flows):
    if type(as_of) is not date:
        raise ValueError('Measurement date required.')
    rate = _number(rate)
    if rate <= -1:
        raise ValueError('Effective interest rate must exceed -100%.')
    flows = list(flows)
    if not flows:
        raise ValueError('Explicit cash flow evidence required.')
    with localcontext() as ctx:
        ctx.prec = 42
        total = Decimal(0)
        for day, amount in flows:
            amount = _number(amount)
            if type(day) is not date or day < as_of or amount < 0:
                raise ValueError('Expected receipts must be nonnegative and dated on or after measurement.')
            total += amount / (1 + rate) ** (Decimal((day-as_of).days)/365)
        return total


def asset_modification(as_of, original_eir, gross_carrying_amount, revised_flows, *, derecognition, evidence_reference):
    """Non-derecognised financial asset only; excludes fees and POCI instruments.
    Derecognition is an independently documented accounting decision, not a 10% asset test.
    """
    if derecognition is not False or not isinstance(evidence_reference, str) or not evidence_reference.strip():
        raise ValueError('Document non-derecognition assessment before measurement.')
    carrying = _number(gross_carrying_amount)
    if carrying < 0:
        raise ValueError('Gross carrying amount cannot be negative.')
    revised = _money(present_value(as_of, original_eir, revised_flows))
    return {'revised_gross_carrying_amount': revised, 'modification_gain_loss': revised-_money(carrying)}


def investment_ecl(as_of, original_eir, contractual_flows, scenarios, *, evidence_reference):
    """Probability-weighted discounted cash shortfalls for lifetime measurement.
    Caller must establish scope, staging, horizon, and evidence; no automatic GL posting.
    Each scenario is (probability, expected dated receipts).
    """
    if not isinstance(evidence_reference, str) or not evidence_reference.strip():
        raise ValueError('Document impairment methodology and evidence.')
    contractual = present_value(as_of, original_eir, contractual_flows)
    scenarios = list(scenarios)
    weights = [_number(p) for p, _ in scenarios]
    if not weights or any(p < 0 or p > 1 for p in weights) or sum(weights) != 1:
        raise ValueError('Scenario probabilities must total exactly one.')
    expected = sum((p * present_value(as_of, original_eir, flows) for p, (_, flows) in zip(weights, scenarios)), Decimal(0))
    return _money(max(Decimal(0), contractual-expected))
