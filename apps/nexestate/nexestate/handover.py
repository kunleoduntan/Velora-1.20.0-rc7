"""Property allocation and handover: ownership passes to the buyer only when the sale is paid (or, with no ERP billing, evidenced)."""
from decimal import Decimal
from sqlalchemy import update
from nexestate.txn import tx
from velora import Document, db, get_doc, throw
from velora.db.tables import get_table
from velora.meta.registry import registry
from nexestate.transactions import amount, lock_property, active


@tx
def sale_settled(agreement):
    """True when every ERP invoice for the sale is posted and fully settled. None when the sale has no ERP billing."""
    from nexestate.instalments import schedule_rows, invoices_of, outstanding
    from nexestate.sales_closure import sale_invoices
    plan = get_doc('Estate Payment Plan', agreement.payment_plan, ignore_permissions=True)
    if plan.plan_type == 'Installment':
        from nexestate.instalments import MAPPING
        if not registry.exists('Sales Invoice') or not all(agreement.get(k) for k in MAPPING):
            return None
        rows = schedule_rows(agreement.name)
        if not rows:
            return False
        names = []
        for r in rows:
            inv = [n for n, d in invoices_of(r['name']) if d == 1]
            if len(inv) != 1:
                return False
            names.append(inv[0])
    else:
        names = [n for (n,) in sale_invoices(agreement.name)]
        if not names:
            return None
    return all((outstanding(n) is not None and outstanding(n) <= 0) for n in names)


class PropertyAllocation(Document):
    def validate(self):
        a = get_doc('Sales Agreement', self.sales_agreement, ignore_permissions=True)
        lock_property(a.property)
        a = get_doc('Sales Agreement', self.sales_agreement, ignore_permissions=True)
        if a.docstatus != 1 or a.status != 'Active':
            throw('Only an active submitted sale can be allocated')
        if self.buyer != a.buyer or self.property != a.property:
            throw('Buyer or property differs from the sale')
        if not self.allocation_date or self.allocation_date < a.agreement_date:
            throw('Allocation date is required and cannot precede the sale')
        if self.status != 'Allocated' or self.previous_property:
            throw('Only a first allocation is supported; upgrades, downgrades and revocations are not enabled')
        self.status = 'Allocated'
        if self.docstatus == 1:
            if any(r['name'] != self.name for r in active('Property Allocation', sales_agreement=self.sales_agreement)) or \
               any(r['name'] != self.name for r in active('Property Allocation', property=self.property)):
                throw('This sale or property is already allocated')
            settled = sale_settled(a)
            if settled is False:
                throw('The sale is not fully paid: every ERP invoice must be posted and settled before handover')
            if settled is None and not (self.allocation_certificate or '').strip():
                throw('The sale has no ERP billing; record the payment evidence in the allocation certificate')

    def on_submit(self):
        p, s = get_table('Property'), get_table('Sales Agreement')
        db.conn().execute(update(p).where(p.c.name == self.property).values(status='Allocated', current_owner=self.buyer, owner_type='Property Buyer'))
        db.conn().execute(update(s).where(s.c.name == self.sales_agreement).values(status='Completed'))

    def before_cancel(self):
        lock_property(self.property)
        if active('Lease Agreement', property=self.property):
            throw('Cancel the lease on this property first')
        p, s = get_table('Property'), get_table('Sales Agreement')
        db.conn().execute(update(p).where(p.c.name == self.property).values(status='Sold', current_owner=None, owner_type=None))
        db.conn().execute(update(s).where(s.c.name == self.sales_agreement).values(status='Active'))
