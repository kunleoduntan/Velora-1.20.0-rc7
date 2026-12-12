"""Instalment sales: a plan creates a fixed schedule; each due row becomes one reviewed, draft ERP Sales Invoice."""
from datetime import date
from decimal import Decimal, ROUND_DOWN
from sqlalchemy import select, update
from nexestate.txn import tx
from velora import Document, db, get_doc, new_doc, throw
from velora.db.tables import get_table
from velora.meta.registry import registry
from nexestate.transactions import amount, add_months

STEP = {'Monthly': 1, 'Quarterly': 3, 'Biannual': 6, 'Annual': 12}
CENT = Decimal('.01')
MAPPING = ('erp_customer', 'erp_revenue_account', 'transfer_evidence', 'tax_review_reason', 'cost_accounting_evidence')


def build_schedule(agreement, plan):
    """(type, due date, amount) rows that add up exactly to the sale price; the last instalment absorbs rounding."""
    price = amount(agreement.sale_price)
    down = (price * Decimal(str(plan.down_payment_percent or 0)) / 100).quantize(CENT, ROUND_DOWN)
    n = int(plan.number_of_installments)
    rest = price - down
    each = (rest / n).quantize(CENT, ROUND_DOWN)
    rows = [('Down Payment', agreement.agreement_date, down)] if down else []
    for i in range(1, n + 1):
        rows.append(('Installment', add_months(agreement.agreement_date, i * STEP[plan.installment_frequency]), each if i < n else rest - each * (n - 1)))
    assert sum((r[2] for r in rows), Decimal(0)) == price
    return rows


def create_schedule(agreement, plan):
    for kind, due, amt in build_schedule(agreement, plan):
        new_doc('Installment Schedule', sales_agreement=agreement.name, buyer=agreement.buyer, property=agreement.property, amount_type=kind, due_date=due, amount=amt, status='Pending').insert(ignore_permissions=True).submit(ignore_permissions=True)


@tx
def schedule_rows(agreement, only_open=False):
    t = get_table('Installment Schedule')
    q = select(t).where(t.c.sales_agreement == agreement, t.c.docstatus == 1).order_by(t.c.due_date, t.c.name)
    return db.conn().execute(q).mappings().all()


@tx
def invoices_of(row):
    if not registry.exists('Sales Invoice'):
        return []
    t = get_table('Sales Invoice')
    return db.conn().execute(select(t.c.name, t.c.docstatus).where(t.c.source_doctype == 'Installment Schedule', t.c.source_document == row, t.c.docstatus != 2)).all()


class InstallmentSchedule(Document):
    def validate(self):
        a = get_doc('Sales Agreement', self.sales_agreement, ignore_permissions=True)
        if a.docstatus != 1 or self.buyer != a.buyer or self.property != a.property or amount(self.amount) <= 0:
            throw('A schedule line must belong to a submitted sale for the same buyer and property')
        if not self.is_new():
            old = getattr(self, '_old', None) or {}
            def norm(v):
                try:
                    return str(Decimal(str(v)).quantize(CENT))
                except Exception:
                    return str(v)[:10]
            if any(k in old and norm(old[k]) != norm(self.get(k)) for k in ('sales_agreement', 'buyer', 'property', 'amount_type', 'due_date', 'amount')):
                throw('Schedule lines are fixed by the sale and cannot be edited')

    def before_cancel(self):
        if invoices_of(self.name):
            throw('This line has an ERP invoice; cancel or delete it first')
        self.status = 'Pending'


@tx
def invoice_instalment(name):
    """Create the draft ERP Sales Invoice for one schedule line (the finance team then reviews and submits it)."""
    if not registry.exists('Sales Invoice'):
        throw('ERP billing requires VeloraERP')
    row = get_doc('Installment Schedule', name, ignore_permissions=True)
    a = get_doc('Sales Agreement', row.sales_agreement, ignore_permissions=True)
    from nexestate.transactions import lock_property
    lock_property(a.property)
    if a.docstatus != 1 or a.status != 'Active':
        throw('The sale is not active')
    if not all(a.get(k) for k in MAPPING):
        throw('Complete the reviewed ERP sale mapping on the sale before invoicing instalments')
    if invoices_of(row.name) or row.status != 'Pending':
        throw('This line has already been invoiced')
    inv = new_doc('Sales Invoice', party=a.erp_customer, currency='NGN', exchange_rate=1, invoice_date=row.due_date, posting_date=row.due_date, due_date=row.due_date,
                  source_doctype='Installment Schedule', source_document=row.name, party_reference=row.name,
                  lines=[dict(account=a.erp_revenue_account, description='Instalment ' + row.name, quantity=1, rate=row.amount)]).insert(ignore_permissions=True)
    t = get_table('Installment Schedule')
    db.conn().execute(update(t).where(t.c.name == row.name).values(status='Invoiced', sales_invoice=inv.name))
    return inv.name


def validate_instalment_invoice(doc, source):
    get_doc('Installment Schedule', source.name, ignore_permissions=True)
    a = get_doc('Sales Agreement', source.sales_agreement, ignore_permissions=True)
    if not all(a.get(k) for k in MAPPING):
        throw('Sale has no reviewed billing authority')
    if doc.party != a.erp_customer or doc.currency != 'NGN' or amount(doc.exchange_rate) != 1 or any(doc.get(k) != source.due_date for k in ('invoice_date', 'posting_date', 'due_date')) or doc.party_reference != source.name:
        throw('ERP invoice must preserve the instalment identity and dates')
    if len(doc.lines) != 1 or amount(doc.grand_total) != amount(source.amount) or amount(doc.tax_amount):
        throw('ERP invoice must reconcile exactly to the instalment')
    l = doc.lines[0]
    if l.account != a.erp_revenue_account or l.item_code or l.tax_code or l.tax_account or amount(l.tax_rate) or amount(l.quantity) != 1 or amount(l.rate) != amount(source.amount) \
            or amount(l.discount_percentage) or amount(l.discount_amount) or l.description != 'Instalment ' + source.name:
        throw('ERP instalment line differs from the authorised schedule')


@tx
def outstanding(invoice_name):
    t = get_table('Sales Invoice')
    r = db.conn().execute(select(t.c.docstatus, t.c.grand_total, t.c.amount_settled).where(t.c.name == invoice_name)).first()
    if not r or r[0] != 1:
        return None
    return Decimal(str(r[1] or 0)) - Decimal(str(r[2] or 0))


@tx
def refresh_schedule(today=None):
    """Mark lines Paid / Overdue from the posted ERP invoices; a line with no posted invoice is never marked Paid."""
    today = today or date.today()
    t = get_table('Installment Schedule')
    changed = 0
    for r in db.conn().execute(select(t.c.name, t.c.status, t.c.due_date, t.c.sales_invoice).where(t.c.docstatus == 1)).all():
        if not r[3]:
            continue
        o = outstanding(r[3])
        new = 'Invoiced' if o is None else ('Paid' if o <= 0 else ('Overdue' if r[2] < today else 'Invoiced'))
        if new != r[1]:
            db.conn().execute(update(t).where(t.c.name == r[0]).values(status=new)); changed += 1
    return changed
