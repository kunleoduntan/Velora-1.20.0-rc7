"""Pure budget-stage calculation; not a posting service or source of authority."""
from dataclasses import dataclass, replace
from decimal import Decimal

ZERO = Decimal('0.00')

@dataclass(frozen=True)
class Position:
    appropriation: Decimal = ZERO
    authority: Decimal = ZERO
    cash: Decimal = ZERO
    committed: Decimal = ZERO
    obligated: Decimal = ZERO
    paid: Decimal = ZERO
    remittance_deductions: Decimal = ZERO

    @property
    def consumed(self):
        return self.committed + self.obligated + self.paid + self.remittance_deductions

    @property
    def available(self):
        return min(self.appropriation, self.authority) - self.consumed

    def apply(self, action, value):
        """Strict model: authority required for commitment and cash for payment.

        Values are exact positive Decimal amounts. No persistence, permissions,
        source idempotency, locking or workflow is implied by this calculation.
        """
        if not isinstance(value, Decimal) or not value.is_finite() or value <= ZERO or value != value.quantize(Decimal('.01')):
            raise ValueError('Positive exact currency amount required')
        moves = {'appropriate': {'appropriation': value}, 'reduce': {'appropriation': -value},
                 'release_authority': {'authority': value}, 'release_cash': {'cash': value},
                 'commit': {'committed': value}, 'release_commitment': {'committed': -value},
                 'obligate': {'committed': -value, 'obligated': value},
                 'pay': {'obligated': -value, 'paid': value},
                 'deduct_remittance': {'remittance_deductions': value}}
        if action not in moves: raise ValueError('Unknown budget action')
        p = replace(self, **{k:getattr(self,k)+v for k,v in moves[action].items()})
        if any(x < ZERO for x in vars(p).values()): raise ValueError('Insufficient source balance')
        if p.authority > p.appropriation or p.cash > p.appropriation or (p.committed+p.obligated+p.paid) > min(p.appropriation,p.authority) or p.paid > p.cash:
            raise ValueError('Budget or cash limit exceeded')
        if action=='commit' and p.available<ZERO: raise ValueError('Budget or cash limit exceeded')
        return p
