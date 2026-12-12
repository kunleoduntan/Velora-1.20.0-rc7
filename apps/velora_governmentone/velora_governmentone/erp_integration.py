"""Controlled opt-in base-currency service procurement. No direct GL writes.

The Commitment reserves a native draft PO. Actual submitted invoices and direct
supplier payments are the source of obligation and payment amounts. Hooks run
inside the native transaction; an invalid reconciliation aborts the ERP posting.
"""
from collections import defaultdict
from decimal import Decimal
from sqlalchemy import select
from velora import get_doc, throw
from velora.db import conn
from velora.db.tables import get_table
from .budget import amount


def dec(value):
    return Decimal(str(value or 0))


def names(dt, **filters):
    t = get_table(dt)
    q = select(t.c.name)
    for field, value in filters.items():
        q = q.where(t.c[field] == value)
    return list(conn().execute(q).scalars())


def active(dt, **filters):
    return [get_doc(dt, n, ignore_permissions=True) for n in names(dt, docstatus=1, **filters)]


def commitment_for_order(order_name, *, include_drafts=False):
    t = get_table('Commitment')
    q = select(t.c.name).where(t.c.purchase_order_reference == order_name,
                              t.c.docstatus.in_([0, 1] if include_drafts else [1]))
    found = list(conn().execute(q).scalars())
    if len(found) > 1:
        throw('Only one live commitment may reference a purchase order.')
    return get_doc('Commitment', found[0], ignore_permissions=True) if found else None


def commitment_for_invoice(invoice):
    if invoice.source_doctype != 'Purchase Order' or not invoice.source_document:
        return None
    return commitment_for_order(invoice.source_document)


def same_year(c, date):
    y = get_doc('Financial Year', c.fiscal_year, ignore_permissions=True)
    if not date or not str(c.commitment_date) <= str(date) <= str(y.end_date):
        throw('Linked ERP transaction must be on or after the commitment and within its financial year.')


def base_only(doc):
    from velora_erp.finance.source_documents import finance_settings
    if doc.currency != finance_settings()['base_currency'] or dec(doc.exchange_rate) != 1:
        throw('Linked GovernmentOne procurement currently supports base currency only.')


def verify_order(c, order):
    base_only(order)
    if not c.supplier or order.party != c.supplier:
        throw('Purchase Order supplier must match the commitment.')
    same_year(c, order.document_date)
    if dec(order.tax_amount) or any(getattr(l, 'item_code', None) or dec(getattr(l, 'tax_rate', 0)) or getattr(l, 'tax_account', None) for l in order.lines):
        throw('Linked government procurement currently supports non-stock, tax-free service lines only.')
    if amount(order.grand_total) != amount(c.amount):
        throw('Purchase Order total must equal the reserved commitment.')


def validate_commitment(c):
    if not c.purchase_order_reference:
        return
    c.purchase_order_reference = c.purchase_order_reference.strip()
    if not c.purchase_order_reference:
        return
    order = get_doc('Purchase Order', c.purchase_order_reference)
    if order.docstatus != 0:
        throw('Reference a draft Purchase Order before authorising the commitment.')
    verify_order(c, order)


def authorise_commitment(c):
    if not c.purchase_order_reference:
        return
    t = get_table('Purchase Order')
    status = conn().execute(select(t.c.docstatus).where(t.c.name == c.purchase_order_reference).with_for_update()).scalar()
    if status != 0:
        throw('Referenced Purchase Order must still be draft.')
    other = commitment_for_order(c.purchase_order_reference)
    if other and other.name != c.name:
        throw('Purchase Order already has a submitted commitment.')
    verify_order(c, get_doc('Purchase Order', c.purchase_order_reference, ignore_permissions=True))


def before_order_submit(doc):
    c = commitment_for_order(doc.name, include_drafts=True)
    if not c:
        return
    from .ledger import lock_year
    lock_year(c.fiscal_year)
    c = commitment_for_order(doc.name, include_drafts=True)
    if not c or c.docstatus != 1:
        throw('Submit the linked GovernmentOne commitment before the Purchase Order.')
    verify_order(c, doc)


def before_order_cancel(doc):
    c = commitment_for_order(doc.name)
    if not c:
        return
    from .ledger import lock_year
    lock_year(c.fiscal_year)
    if active('Purchase Invoice', source_doctype='Purchase Order', source_document=doc.name):
        throw('Cancel linked supplier invoices before cancelling the Purchase Order.')


def verify_invoice(c, invoice, order):
    base_only(invoice)
    same_year(c, invoice.posting_date)
    if str(invoice.posting_date) < str(order.document_date) or invoice.party != c.supplier:
        throw('Invoice must match the authorised supplier and follow the purchase order.')
    if dec(invoice.tax_amount) or invoice.update_stock or invoice.is_amortised_cost or invoice.is_shared_cost:
        throw('Stock, tax, amortisation and shared costs are not enabled on linked government invoices.')
    if any(l.account != c.account or getattr(l, 'item_code', None) or getattr(l, 'tax_account', None) or dec(getattr(l, 'tax_rate', 0)) or getattr(l, 'fixed_asset', None) or getattr(l, 'asset', None) for l in invoice.lines):
        throw('All invoice lines must be tax-free services posted to the authorised budget expense account.')
    if get_doc('Account', c.account, ignore_permissions=True).root_type != 'Expense':
        throw('Linked service procurement requires an expense account.')
    order_lines={l.name:l for l in order.lines}
    for line in invoice.lines:
        src=order_lines.get(line.source_line)
        if not src or getattr(line,'purchase_receipt',None) or dec(getattr(line,'matched_quantity',0)) or any(dec(getattr(line,f,0))!=dec(getattr(src,f,0)) for f in ('rate','discount_percentage','discount_amount')):
            throw('Linked invoice must preserve the native order line price and may not use inventory receipt matching.')
    if amount(invoice.base_grand_total) != amount(invoice.grand_total):
        throw('Invoice base and transaction totals must match.')


def verify_posting(doc, expected, year):
    """Compare actual native active ledger rows, never generate adjustments."""
    if not doc.posting_batch:
        throw('Linked financial transaction has no native posting batch.')
    b = get_doc('Financial Posting Batch', doc.posting_batch, ignore_permissions=True)
    if b.source_doctype != doc.doctype or b.source_name != doc.name or b.posting_status != 'Posted' or b.financial_year != year:
        throw('Native posting batch does not match the government source and year.')
    t = get_table('Account Ledger Record')
    rows = conn().execute(select(t.c.account, t.c.base_debit, t.c.base_credit, t.c.posting_batch, t.c.financial_year).where(t.c.source_doctype == doc.doctype, t.c.source_name == doc.name)).all()
    actual = defaultdict(lambda: [Decimal(0), Decimal(0)])
    for account, debit, credit, batch, fy in rows:
        if batch != b.name or fy != year:
            throw('Unexpected native posting batch or financial year.')
        actual[account][0] += dec(debit)
        actual[account][1] += dec(credit)
    if not rows or dict(actual) != expected:
        throw('Native GL postings do not reconcile to the authorised transaction.')


def before_invoice_submit(doc):
    c = commitment_for_invoice(doc)
    if not c:
        return
    from .ledger import lock_year
    lock_year(c.fiscal_year)
    order = get_doc('Purchase Order', doc.source_document, ignore_permissions=True)
    if order.docstatus != 1:
        throw('Submitted government purchase order required.')
    verify_order(c, order)
    verify_invoice(c, doc, order)
    gross = sum((amount(i.grand_total) for i in active('Purchase Invoice', source_doctype='Purchase Order', source_document=order.name)), Decimal(0))
    if gross + amount(doc.grand_total) > amount(c.amount):
        throw('Cumulative invoicing exceeds the government commitment.')


def after_invoice_submit(doc):
    c = commitment_for_invoice(doc)
    if c:
        from .ledger import position_map
        position_map(c.fiscal_year)


def before_invoice_cancel(doc):
    c = commitment_for_invoice(doc)
    if c:
        from .ledger import lock_year
        lock_year(c.fiscal_year)
        if dec(doc.amount_settled):
            throw('Cancel linked settlements before cancelling the government invoice.')


def payment_context(doc):
    """Only a direct one-invoice cash payment is supported for linked invoices."""
    linked = []
    for line in doc.lines or []:
        if not line.invoice_reference:
            continue
        if not names('Purchase Invoice', name=line.invoice_reference):
            continue
        invoice = get_doc('Purchase Invoice', line.invoice_reference, ignore_permissions=True)
        c = commitment_for_invoice(invoice)
        if c:
            linked.append((c, invoice, line))
    if not linked:
        return None
    if len(linked) != 1 or len(doc.lines) != 1 or doc.purpose != 'Supplier Payment':
        throw('Linked government invoice requires a separate direct Supplier Payment, without mixed allocations or deductions.')
    c, invoice, line = linked[0]
    base_only(doc)
    same_year(c, doc.posting_date)
    if invoice.docstatus != 1 or str(doc.posting_date) < str(invoice.posting_date) or line.party_type != 'Supplier' or line.party != invoice.party or line.account != get_doc('Supplier', invoice.party, ignore_permissions=True).control_account:
        throw('Supplier payment must match the active linked invoice.')
    v = amount(line.allocation_amount)
    if v != amount(line.amount) or v != amount(doc.total_amount) or (line.entry_side or 'Debit') != 'Debit' or doc.is_shared_cost or doc.is_amortised_cost:
        throw('Only full direct cash allocations are enabled for linked government invoices.')
    return c, invoice, v


def before_payment_submit(doc):
    ctx = payment_context(doc)
    if ctx:
        from .ledger import lock_year
        lock_year(ctx[0].fiscal_year)


def after_payment_submit(doc):
    ctx = payment_context(doc)
    if ctx:
        from .ledger import position_map
        position_map(ctx[0].fiscal_year)


def before_payment_cancel(doc):
    ctx = payment_context(doc)
    if ctx:
        from .ledger import lock_year
        lock_year(ctx[0].fiscal_year)


def before_unapplied_submit(doc):
    if doc.purchase_invoice:
        invoice = get_doc('Purchase Invoice', doc.purchase_invoice, ignore_permissions=True)
        if commitment_for_invoice(invoice):
            throw('Unapplied settlement is not enabled for linked government invoices; use a direct Supplier Payment.')


def before_purchase_return(doc):
    if doc.source_invoice:
        invoice = get_doc('Purchase Invoice', doc.source_invoice, ignore_permissions=True)
        if commitment_for_invoice(invoice):
            throw('Purchase returns for linked government invoices are not enabled; use controlled invoice cancellation.')


def activity(year, commitments, *, events=None):
    """Return per-commitment gross obligations and direct cash settlements.

    Every counted value is verified against the native ledger and settlement state.
    Called inside the budget year transaction, after native ERP on_submit.
    """
    result = {}
    for c in commitments.values():
        if not c.purchase_order_reference:
            continue
        order = get_doc('Purchase Order', c.purchase_order_reference, ignore_permissions=True)
        if order.docstatus != 1:
            continue
        verify_order(c, order)
        gross = paid = Decimal(0)
        for invoice in active('Purchase Invoice', source_doctype='Purchase Order', source_document=order.name):
            verify_invoice(c, invoice, order)
            v = amount(invoice.grand_total)
            payable = get_doc('Supplier', invoice.party, ignore_permissions=True).control_account
            verify_posting(invoice, {c.account:[v,Decimal(0)], payable:[Decimal(0),v]}, year)
            gross += v
            if events is not None: events.append((str(invoice.posting_date),5,invoice.name,c,v))
            pt, pl = get_table('Payment'), get_table('Payment Line')
            q = select(pt.c.name).join(pl, (pl.c.parent == pt.c.name) & (pl.c.parenttype == 'Payment') & (pl.c.parentfield == 'lines')).where(pt.c.docstatus == 1, pl.c.invoice_reference == invoice.name).distinct()
            settled = Decimal(0)
            for n in conn().execute(q).scalars():
                payment = get_doc('Payment', n, ignore_permissions=True)
                ctx = payment_context(payment)
                if not ctx or ctx[1].name != invoice.name or payment.allocation_status != 'Applied':
                    throw('Unexpected active payment allocation for government invoice.')
                pv = ctx[2]
                verify_posting(payment, {payable:[pv,Decimal(0)], payment.cash_account:[Decimal(0),pv]}, year)
                settled += pv
                if events is not None: events.append((str(payment.posting_date),6,payment.name,c,pv))
            if settled != dec(invoice.amount_settled) or settled > v:
                throw('Government invoice settlement does not reconcile to direct native payments.')
            paid += settled
        if gross > amount(c.amount):
            throw('Government invoice totals exceed the reserved commitment.')
        result[c.name] = (gross, paid)
    return result


def before_order_delete(doc):
    if commitment_for_order(doc.name,include_drafts=True):
        throw('Resolve the linked GovernmentOne commitment before deleting the Purchase Order.')
