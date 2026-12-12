"""Estate service-charge budgets and per-property invoices. Billing is a draft ERP Sales Invoice; ERP owns the ledger."""
from decimal import Decimal, ROUND_HALF_UP
from sqlalchemy import select
from nexestate.txn import tx
from velora import Document, db, get_doc, new_doc, throw
from velora.db.tables import get_table
from velora.meta.registry import registry
from nexestate.transactions import amount, lock_property, active

CENT = Decimal('.01')


@tx
def estate_properties(estate):
    t = get_table('Property')
    return db.conn().execute(select(t).where(t.c.estate == estate, t.c.status != 'Cancelled')).mappings().all()


@tx
def consumption(budget, props):
    """Submitted meter-reading consumption in the budget year, per property, for the budget's utility type."""
    if not budget.consumption_utility_type:
        throw('Choose the utility type whose consumption decides the allocation')
    from datetime import date
    year = int(budget.budget_year)
    m, r = get_table('Utility Meter'), get_table('NexEstate Meter Reading')
    q = select(m.c.property, r.c.consumption).join(r, r.c.meter == m.c.name).where(
        r.c.docstatus == 1, m.c.utility_type == budget.consumption_utility_type, m.c.property.in_(props), r.c.reading_date >= date(year, 1, 1), r.c.reading_date <= date(year, 12, 31))
    use = {p: Decimal(0) for p in props}
    for prop, c in db.conn().execute(q).all():
        if Decimal(str(c or 0)) < 0:
            throw('A meter reading has negative consumption')
        use[prop] += Decimal(str(c or 0))
    return use


@tx
def allocated_share(budget, prop):
    """The property's share of the approved annual budget, computed — never typed — so invoices cannot over-bill."""
    props = estate_properties(budget.estate)
    if not any(p['name'] == prop for p in props):
        throw('The property does not belong to the budget estate')
    total = amount(budget.total_budgeted_amount)
    if budget.allocation_method == 'Equal Allocation':
        return (total / len(props)).quantize(CENT, ROUND_HALF_UP)
    if budget.allocation_method == 'Area-based':
        areas = {p['name']: amount(p['building_size_sqm']) for p in props}
        if any(a <= 0 for a in areas.values()):
            throw('Area-based allocation needs a positive building size on every property in the estate')
        return (total * areas[prop] / sum(areas.values())).quantize(CENT, ROUND_HALF_UP)
    if budget.allocation_method == 'Consumption-based':
        use = consumption(budget, [p['name'] for p in props])
        whole = sum(use.values(), Decimal(0))
        if whole <= 0:
            throw('No metered consumption was recorded for the budget year')
        return (total * use[prop] / whole).quantize(CENT, ROUND_HALF_UP)
    throw('Unsupported allocation method')


class ServiceChargeBudget(Document):
    def validate(self):
        if not self.estate or not self.budget_year:
            throw('Estate and budget year are required')
        get_doc('Estate', self.estate)
        seen, total = set(), Decimal(0)
        if not self.items:
            throw('Add at least one budget item')
        for i in self.items:
            a = amount(i.budgeted_amount)
            if not i.category or i.category in seen or a <= 0:
                throw('Each budget item needs a unique category and a positive amount')
            seen.add(i.category)
            total += a
        self.total_budgeted_amount = total
        if self.allocation_method not in ('Equal Allocation', 'Area-based', 'Consumption-based'):
            throw('Select an allocation method')
        if self.allocation_method == 'Consumption-based' and not self.consumption_utility_type:
            throw('Choose the utility type whose consumption decides the allocation')
        self.status = 'Approved' if self.docstatus == 1 else 'Draft'
        if self.docstatus == 1:
            for r in active('Service Charge Budget', estate=self.estate, budget_year=self.budget_year):
                if r['name'] != self.name:
                    throw('An approved budget already exists for this estate and year')
            if not estate_properties(self.estate):
                throw('The estate has no properties to allocate the budget to')

    def before_cancel(self):
        if active('Service Charge Invoice', service_charge_budget=self.name):
            throw('Cancel the service charge invoices first')
        self.status = 'Draft'


@tx
def sc_invoices(source):
    if not registry.exists('Sales Invoice'):
        return []
    t = get_table('Sales Invoice')
    return db.conn().execute(select(t.c.name, t.c.docstatus).where(t.c.source_doctype == 'Service Charge Invoice', t.c.source_document == source, t.c.docstatus != 2)).all()


class ServiceChargeInvoice(Document):
    def validate(self):
        if not registry.exists('Sales Invoice'):
            throw('ERP billing requires VeloraERP')
        p = lock_property(self.property)
        budget = get_doc('Service Charge Budget', self.service_charge_budget)
        if budget.docstatus != 1:
            throw('The service charge budget must be approved')
        if p.estate != budget.estate:
            throw('The property does not belong to the budget estate')
        self.estate = budget.estate
        if not (self.billing_period_from and self.billing_period_to and self.invoice_date and self.due_date):
            throw('Billing period, invoice date and due date are required')
        if self.billing_period_to < self.billing_period_from or self.due_date < self.invoice_date:
            throw('Invalid billing period or due date')
        year = int(budget.budget_year)
        if self.billing_period_from.year != year or self.billing_period_to.year != year:
            throw('The billing period must fall inside the budget year')
        if amount(self.penalty_amount):
            throw('Penalties are not supported')
        share = allocated_share(budget, self.property)
        self.allocated_share = share
        total = amount(self.amount)
        if total <= 0:
            throw('Amount must be positive')
        from velora_erp.finance.source_documents import finance_settings
        if finance_settings()['base_currency'] != 'NGN':
            throw('Only NGN base currency supported')
        if not self.erp_customer or not self.erp_revenue_account:
            throw('ERP customer and revenue account are required')
        c, a = get_doc('Customer', self.erp_customer), get_doc('Account', self.erp_revenue_account)
        if c.disabled or a.root_type != 'Income' or a.is_group or a.is_control_account or a.disabled:
            throw('Invalid ERP mapping')
        self.total_amount, self.outstanding_amount, self.sales_invoice, self.status = total, None, None, 'Unpaid'
        if self.docstatus == 1:
            billed = Decimal(0)
            for r in active('Service Charge Invoice', property=self.property, service_charge_budget=self.service_charge_budget):
                if r['name'] == self.name:
                    continue
                if r['billing_period_from'] <= self.billing_period_to and self.billing_period_from <= r['billing_period_to']:
                    throw('Billing period overlaps an existing service charge invoice')
                billed += amount(r['total_amount'])
            if billed + total > share:
                throw(f'Invoices would exceed the property allocation of {share}')

    def on_submit(self):
        new_doc('Sales Invoice', party=self.erp_customer, currency='NGN', exchange_rate=1, invoice_date=self.invoice_date, posting_date=self.invoice_date,
                due_date=self.due_date, source_doctype=self.doctype, source_document=self.name, party_reference=self.name,
                lines=[dict(account=self.erp_revenue_account, description='Service charge ' + self.name, quantity=1, rate=self.total_amount)]).insert()

    def before_cancel(self):
        lock_property(self.property)
        if sc_invoices(self.name):
            throw('Cancel or delete the linked ERP invoice first')
        self.status = 'Unpaid'


def validate_invoice(doc, source):
    get_doc('Service Charge Invoice', source.name)
    if doc.party != source.erp_customer or doc.currency != 'NGN' or amount(doc.exchange_rate) != 1 or doc.invoice_date != source.invoice_date \
            or doc.posting_date != source.invoice_date or doc.due_date != source.due_date or doc.party_reference != source.name:
        throw('ERP invoice must preserve service charge source identity and dates')
    if len(doc.lines) != 1 or amount(doc.grand_total) != amount(source.total_amount) or amount(doc.tax_amount):
        throw('ERP invoice must reconcile exactly to the service charge source')
    l = doc.lines[0]
    if l.account != source.erp_revenue_account or l.item_code or l.tax_code or l.tax_account or amount(l.tax_rate) or amount(l.quantity) != 1 \
            or amount(l.rate) != amount(source.total_amount) or amount(l.discount_percentage) or amount(l.discount_amount) or l.description != 'Service charge ' + source.name:
        throw('ERP service charge line differs from authorised source')
