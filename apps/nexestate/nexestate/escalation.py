"""Contractual rent escalation: an annual or biennial step, compounding percentage or a fixed addition."""
from decimal import Decimal, ROUND_HALF_UP
from velora import get_doc, throw
from velora import Document
from nexestate.transactions import amount

CENT = Decimal('.01')
STEP_MONTHS = {'Annual': 12, 'Biennial': 24}


class RentEscalationRule(Document):
    def validate(self):
        if not self.rule_name or not str(self.rule_name).strip():
            throw('Rule name is required')
        if self.frequency not in STEP_MONTHS:
            throw('Annual and Biennial escalation are supported; apply a renewal rent through a new lease')
        if self.escalation_type == 'Percentage':
            p = Decimal(str(self.escalation_percent or 0))
            if not p.is_finite() or p <= 0 or p > 100 or amount(self.escalation_fixed_amount):
                throw('Percentage escalation must be above 0 and at most 100, with no fixed amount')
        elif self.escalation_type == 'Fixed Amount':
            if amount(self.escalation_fixed_amount) <= 0 or Decimal(str(self.escalation_percent or 0)):
                throw('Fixed escalation needs a positive amount and no percentage')
        else:
            throw('Choose Percentage or Fixed Amount')
        if not self.is_new():
            from sqlalchemy import select
            from velora import db
            from velora.db.tables import get_table
            t = get_table('Lease Agreement')
            if db.conn().execute(select(t.c.name).where(t.c.escalation_rule == self.name, t.c.docstatus == 1).limit(1)).first():
                old = getattr(self, '_old', None) or {}
                if any(str(old.get(k)) != str(self.get(k)) for k in ('escalation_type', 'escalation_percent', 'escalation_fixed_amount', 'frequency') if k in old):
                    throw('A rule used by a submitted lease cannot be changed; create a new rule')

    def before_delete(self):
        throw('Escalation rules are kept for the lease record')


def steps_elapsed(lease, due):
    rule = get_doc('Rent Escalation Rule', lease.escalation_rule, ignore_permissions=True)
    months = (due.year - lease.lease_start_date.year) * 12 + due.month - lease.lease_start_date.month
    return rule, max(months, 0) // STEP_MONTHS[rule.frequency]


def rent_for(lease, due):
    """The rent due on a billing-cycle start date, after every completed escalation step."""
    rent = amount(lease.rent_amount)
    if not lease.escalation_rule:
        return rent
    rule, n = steps_elapsed(lease, due)
    for _ in range(n):
        if rule.escalation_type == 'Percentage':
            rent = (rent * (1 + Decimal(str(rule.escalation_percent)) / 100)).quantize(CENT, ROUND_HALF_UP)
        else:
            rent += amount(rule.escalation_fixed_amount)
    return rent
