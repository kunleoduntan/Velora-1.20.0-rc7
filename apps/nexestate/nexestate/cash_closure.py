"""Landlord agency accounting and tenant security deposits. ERP owns every ledger posting.

Landlord rent collected on behalf of an owner is NOT company revenue:
    Dr Bank            1,000
        Cr Landlord funds payable (liability)   900
        Cr Management commission income         100
Paying the landlord clears the liability:
    Dr Landlord funds payable   900
        Cr Bank                  900
A tenant security deposit is a customer advance (a liability to the tenant). It may only be applied to that lease's
rent or property charges, and refunded after the lease ends. ERP calls back into the validators at the bottom of this module
(registered in hooks.py) so that no one can use, refund or detach these ERP documents outside the NexEstate source.
"""
from decimal import Decimal, ROUND_HALF_UP
from sqlalchemy import select, update
from velora import Document, db, get_doc, new_doc, throw
from velora.db.tables import get_table
from velora.meta.registry import registry
from nexestate.transactions import amount, lock_property, active

CENT = Decimal('.01')
METHODS = ('Bank Transfer', 'Cash', 'Cheque', 'Card', 'Mobile Money', 'Other')


def need_erp():
    if not all(registry.exists(d) for d in ('Receipt', 'Payment', 'Bank Account', 'Account')):
        throw('Landlord, deposit and service-charge accounting requires VeloraERP')
    from velora_erp import hooks as erp_hooks
    if getattr(erp_hooks, 'external_advance_claim_guard', 0) != 1 or getattr(erp_hooks, 'external_cash_source_contract', 0) != 1 or getattr(erp_hooks, 'external_advance_source_contract', 0) != 1:
        throw('Install the compatible VeloraERP external cash and advance protection update before processing estate funds.')
    from velora_erp.finance.source_documents import finance_settings
    if finance_settings()['base_currency'] != 'NGN':
        throw('Only NGN base currency is supported')


def account(name, root, label):
    if not name:
        throw(f'{label} is required')
    a = get_doc('Account', name)
    if a.disabled or a.is_group or a.is_control_account or a.root_type != root:
        throw(f'{label} must be an active {root.lower()} account that is not a group or control account')
    return a


def bank(name):
    if not name:
        throw('ERP bank account is required')
    b = get_doc('Bank Account', name)
    if b.disabled or (b.currency and str(b.currency).upper() != 'NGN'):
        throw('Select an active NGN bank account')
    return b


def lock_row(doctype, name):
    t = get_table(doctype)
    if not db.conn().execute(select(t.c.name).where(t.c.name == name).with_for_update()).scalar():
        throw(f'{doctype} {name} does not exist')


def erp_docs(doctype, source_doctype, source_name):
    t = get_table(doctype)
    return db.conn().execute(select(t.c.name, t.c.docstatus).where(t.c.source_doctype == source_doctype, t.c.source_document == source_name, t.c.docstatus != 2)).all()


def same_liability_account(acct, own):
    """One landlord-funds account for every landlord document, so the ledger balance reconciles to the landlord statements."""
    for dt in ('Landlord Collection', 'Landlord Settlement'):
        for r in active(dt):
            if (dt, r['name']) != own and r.get('landlord_liability_account') and r['landlord_liability_account'] != acct:
                throw(f"Use the same landlord funds payable account as earlier documents ({r['landlord_liability_account']})")


# ---- landlord funds --------------------------------------------------------------------------------------------------
def collected(landlord, exclude=None):
    """Landlord's share of rent whose ERP receipt is actually posted (submitted)."""
    total = Decimal(0)
    for c in active('Landlord Collection', landlord=landlord):
        if c['name'] == exclude:
            continue
        if any(d == 1 for _, d in erp_docs('Receipt', 'Landlord Collection', c['name'])):
            total += amount(c['landlord_amount'])
    return total


def reserved(landlord, exclude=None):
    return sum((amount(s['net_payable']) for s in active('Landlord Settlement', landlord=landlord) if s['name'] != exclude), Decimal(0))


def available(landlord, exclude_collection=None, exclude_settlement=None):
    return collected(landlord, exclude_collection) - reserved(landlord, exclude_settlement)


class LandlordCollection(Document):
    def validate(self):
        need_erp()
        if not self.lease:
            throw('Lease required')
        lease = get_doc('Lease Agreement', self.lease)
        lock_property(lease.property)
        lease = get_doc('Lease Agreement', self.lease)
        if lease.docstatus != 1 or not lease.landlord:
            throw('Only submitted landlord-managed leases are eligible')
        if lease.landlord != self.landlord:
            throw('The lease belongs to a different landlord')
        if self.tenant and self.tenant != lease.tenant or self.property and self.property != lease.property:
            throw('Lease party or property mismatch')
        self.tenant, self.property = lease.tenant, lease.property
        ll = get_doc('Landlord', self.landlord)
        lock_row('Landlord', self.landlord)
        if ll.status != 'Active':
            throw('The landlord is not active')
        if amount(ll.agency_commission_percent):
            throw('Agency commission is not supported; record the whole management commission in Management Fee Percent')
        pct = Decimal(str(ll.management_fee_percent or 0))
        if not pct.is_finite() or pct < 0 or pct >= 100:
            throw('The landlord management commission must be from 0 to under 100 percent')
        total = amount(self.amount)
        if total <= 0:
            throw('Rent collected must be positive')
        if not self.collection_date or self.collection_date > lease.lease_end_date:
            throw('Collection date is required and cannot be after the lease ends')
        if not self.payment_reference or not str(self.payment_reference).strip():
            throw('Payment reference is required')
        if self.payment_method not in METHODS:
            throw('Select a valid payment method')
        commission = (total * pct / 100).quantize(CENT, ROUND_HALF_UP)
        self.commission_percent, self.commission_amount, self.landlord_amount = float(pct), commission, total - commission
        bank(self.bank_account)
        account(self.landlord_liability_account, 'Liability', 'Landlord funds payable account')
        if commission:
            account(self.commission_income_account, 'Income', 'Commission income account')
        same_liability_account(self.landlord_liability_account, (self.doctype, self.name))
        self.status = 'Collection Request'
        if self.docstatus == 1:
            for r in active('Landlord Collection', payment_reference=self.payment_reference):
                if r['name'] != self.name:
                    throw('This payment reference has already been recorded')

    def on_submit(self):
        d = self
        lines = [dict(account=d.landlord_liability_account, entry_side='Credit', amount=d.landlord_amount, description='Rent held for landlord ' + d.landlord)]
        if amount(d.commission_amount):
            lines.append(dict(account=d.commission_income_account, entry_side='Credit', amount=d.commission_amount, description='Management commission ' + d.name))
        new_doc('Receipt', receipt_date=d.collection_date, posting_date=d.collection_date, purpose='Other Receipt', currency='NGN', exchange_rate=1,
                payment_method=d.payment_method, bank_account=d.bank_account, source_doctype=d.doctype, source_document=d.name,
                external_reference=d.payment_reference, received_from=d.tenant, narration=f'Rent collected for landlord {d.landlord}: {d.name}', lines=lines).insert()

    def before_cancel(self):
        lock_row('Landlord', self.landlord)
        if erp_docs('Receipt', self.doctype, self.name):
            throw('Cancel or delete the linked ERP receipt first')
        self.status = 'Cancelled'


class LandlordSettlement(Document):
    def validate(self):
        need_erp()
        ll = get_doc('Landlord', self.landlord)
        lock_row('Landlord', self.landlord)
        if ll.status != 'Active':
            throw('The landlord is not active')
        if not self.period_from or not self.period_to or self.period_to < self.period_from:
            throw('Invalid settlement period')
        if not self.payment_date or not self.payment_reference or not str(self.payment_reference).strip():
            throw('Payment date and payment reference are required')
        if any(amount(getattr(self, k)) for k in ('management_fee', 'maintenance_expenses', 'agency_commission', 'other_deductions')):
            throw('Deductions are not supported: commission is taken when rent is collected and the whole net amount is paid out')
        if self.payment_method not in METHODS:
            throw('Select a valid payment method')
        net = amount(self.net_payable)
        if net <= 0:
            throw('Net payable must be positive')
        free = available(self.landlord, exclude_settlement=self.name)
        self.rent_received = free
        if net > free:
            throw(f'Net payable exceeds the funds held for this landlord ({free})')
        bank(self.bank_account)
        account(self.landlord_liability_account, 'Liability', 'Landlord funds payable account')
        same_liability_account(self.landlord_liability_account, (self.doctype, self.name))
        for c in active('Landlord Collection', landlord=self.landlord):
            if c['landlord_liability_account'] != self.landlord_liability_account:
                throw('Use the landlord funds payable account that the rent was collected into')
        self.status = 'Approved' if self.docstatus == 1 else 'Draft'

    def on_submit(self):
        d = self
        new_doc('Payment', payment_date=d.payment_date, posting_date=d.payment_date, purpose='Other Payment', currency='NGN', exchange_rate=1,
                payment_method=d.payment_method, bank_account=d.bank_account, source_doctype=d.doctype, source_document=d.name,
                external_reference=d.payment_reference, beneficiary=d.landlord, narration=f'Settlement to landlord {d.landlord}: {d.name}',
                lines=[dict(account=d.landlord_liability_account, entry_side='Debit', amount=d.net_payable, description='Landlord settlement ' + d.name)]).insert()

    def before_cancel(self):
        lock_row('Landlord', self.landlord)
        if erp_docs('Payment', self.doctype, self.name):
            throw('Cancel or delete the linked ERP payment first')
        self.status = 'Draft'


def _check_cash_header(doc, source, direction, date_field, source_date, purpose):
    if doc.purpose != purpose or doc.currency != 'NGN' or amount(doc.exchange_rate) != 1:
        throw(f'The ERP {direction} must be an NGN {purpose} that preserves the estate source')
    if getattr(doc, date_field) != source_date or doc.posting_date != source_date or doc.bank_account != source.bank_account or doc.external_reference != source.payment_reference:
        throw(f'The ERP {direction} date, bank account or reference differs from its estate source')


def _same_lines(doc, expected):
    norm = lambda a: str(Decimal(str(a)).quantize(CENT))
    got = sorted((l.account, (l.entry_side or '').title(), norm(l.amount), l.party_type or '', l.party or '', l.invoice_reference or '') for l in doc.lines)
    expected = [(a, s, norm(m), *rest) for a, s, m, *rest in expected]
    if got != sorted(expected) or any(amount(l.allocation_amount) for l in doc.lines):
        throw('ERP lines differ from the authorised estate source')


def validate_collection_receipt(doc, source, event):
    get_doc('Landlord Collection', source.name)
    _check_cash_header(doc, source, 'receipt', 'receipt_date', source.collection_date, 'Other Receipt')
    exp = [(source.landlord_liability_account, 'Credit', str(amount(source.landlord_amount)), '', '', '')]
    if amount(source.commission_amount):
        exp.append((source.commission_income_account, 'Credit', str(amount(source.commission_amount)), '', '', ''))
    _same_lines(doc, exp)
    if event == 'cancel':
        lock_row('Landlord', source.landlord)
        if available(source.landlord, exclude_collection=source.name) < 0:
            throw('Cancelling this receipt would leave submitted landlord settlements without funds; cancel those settlements first')


def validate_settlement_payment(doc, source, event):
    get_doc('Landlord Settlement', source.name)
    _check_cash_header(doc, source, 'payment', 'payment_date', source.payment_date, 'Other Payment')
    _same_lines(doc, [(source.landlord_liability_account, 'Debit', str(amount(source.net_payable)), '', '', '')])
    if event != 'cancel':
        lock_row('Landlord', source.landlord)
        if available(source.landlord) < 0:
            throw('Landlord settlements exceed the funds held for this landlord')


# ---- tenant security deposits ----------------------------------------------------------------------------------------
class SecurityDeposit(Document):
    def validate(self):
        need_erp()
        lease = get_doc('Lease Agreement', self.lease)
        lock_property(lease.property)
        lease = get_doc('Lease Agreement', self.lease)
        if lease.docstatus != 1:
            throw('Only submitted leases are eligible')
        if self.tenant and self.tenant != lease.tenant or self.property and self.property != lease.property:
            throw('Lease party or property mismatch')
        self.tenant, self.property = lease.tenant, lease.property
        total = amount(self.deposit_amount)
        if total <= 0 or not self.date_received:
            throw('A positive deposit amount and the date received are required')
        if self.date_received > lease.lease_end_date:
            throw('The deposit cannot be received after the lease ends')
        if self.payment_method not in METHODS:
            throw('Select a valid payment method')
        if not self.erp_customer or (lease.erp_customer and lease.erp_customer != self.erp_customer):
            throw('Select the ERP customer for the tenant (it must match the lease customer if the lease has one)')
        customer = get_doc('Customer', self.erp_customer)
        if customer.disabled or not customer.advance_account:
            throw('The ERP customer must be active and have a Customer Advance Account')
        account(customer.advance_account, 'Liability', 'Customer advance account')
        bank(self.bank_account)
        held = sum((amount(r['deposit_amount']) for r in active('Security Deposit', lease=self.lease) if r['name'] != self.name), Decimal(0))
        if held + total > amount(lease.security_deposit_amount):
            throw(f'Deposits would exceed the lease security deposit of {amount(lease.security_deposit_amount)}')
        if not self.is_new() or self.docstatus == 0:
            pass
        self.status = self.status if self.docstatus == 1 else 'Held'

    def on_submit(self):
        d = self
        customer = get_doc('Customer', d.erp_customer)
        new_doc('Receipt', receipt_date=d.date_received, posting_date=d.date_received, purpose='Customer Advance', currency='NGN', exchange_rate=1,
                payment_method=d.payment_method, bank_account=d.bank_account, source_doctype=d.doctype, source_document=d.name,
                external_reference=d.payment_reference, narration=f'Security deposit {d.name} for lease {d.lease}',
                lines=[dict(account=customer.advance_account, entry_side='Credit', amount=d.deposit_amount, party_type='Customer', party=d.erp_customer, description='Security deposit ' + d.name)]).insert()
        t = get_table('Security Deposit')
        # the receipt name is recorded for refunds and applications; the submitted document itself stays immutable otherwise
        rec = erp_docs('Receipt', d.doctype, d.name)
        db.conn().execute(update(t).where(t.c.name == d.name).values(receipt=rec[0][0]))

    def before_cancel(self):
        lock_property(self.property)
        if erp_docs('Receipt', self.doctype, self.name):
            throw('Cancel or delete the linked ERP receipt first')


def validate_deposit_receipt(doc, source, event):
    get_doc('Security Deposit', source.name)
    if doc.purpose != 'Customer Advance' or doc.currency != 'NGN' or amount(doc.exchange_rate) != 1:
        throw('The ERP receipt must be an NGN Customer Advance that preserves the deposit source')
    if doc.receipt_date != source.date_received or doc.posting_date != source.date_received or doc.bank_account != source.bank_account or doc.external_reference != source.payment_reference:
        throw('The ERP receipt date, bank account or reference differs from its deposit source')
    customer = get_doc('Customer', source.erp_customer)
    _same_lines(doc, [(customer.advance_account, 'Credit', str(amount(source.deposit_amount)), 'Customer', source.erp_customer, '')])
    if event == 'cancel':
        t, p = get_table('Unapplied Settlement'), get_table('Payment')
        if db.conn().execute(select(t.c.name).where(t.c.receipt == doc.name, t.c.docstatus == 1).limit(1)).first() or \
           db.conn().execute(select(p.c.name).where(p.c.refund_receipt == doc.name, p.c.docstatus.in_([0, 1])).limit(1)).first():
            throw('This deposit has been applied or refunded; cancel those documents first')


def validate_advance_use(receipt, action, doc, invoice=None):
    deps = active('Security Deposit', receipt=receipt.name)
    if len(deps) != 1:
        throw('This advance is not linked to exactly one submitted security deposit')
    dep = deps[0]
    if action == 'apply':
        if not invoice or invoice.source_doctype not in ('Rent Invoice', 'Service Charge Invoice') or not invoice.source_document:
            throw('A security deposit may only be applied to rent or service charge invoiced for its own lease')
        src = get_doc(invoice.source_doctype, invoice.source_document, ignore_permissions=True)
        ok = src.lease == dep['lease'] if invoice.source_doctype == 'Rent Invoice' else src.property == dep['property']
        if not ok or src.docstatus != 1 or invoice.party != dep['erp_customer']:
            throw('A security deposit may only be applied to charges of its own lease and tenant')
    elif action == 'refund':
        lease = get_doc('Lease Agreement', dep['lease'], ignore_permissions=True)
        if doc.posting_date <= lease.lease_end_date:
            throw('A security deposit can only be refunded after the lease has ended')
        if doc.customer and doc.customer != dep['erp_customer']:
            throw('The refund must go to the tenant who paid the deposit')
    else:
        throw('Unsupported deposit action')


def refresh_deposit(doc, *args):
    """Keep the deposit's applied/refunded figures in step with ERP (runs after an application or refund is submitted or cancelled)."""
    receipt = doc.get('receipt') or doc.get('refund_receipt')
    if not receipt or not registry.exists('Security Deposit'):
        return
    t = get_table('Security Deposit')
    row = db.conn().execute(select(t.c.name, t.c.deposit_amount).where(t.c.receipt == receipt, t.c.docstatus == 1)).first()
    if not row:
        return
    u, p = get_table('Unapplied Settlement'), get_table('Payment')
    applied = sum((Decimal(str(a or 0)) for (a,) in db.conn().execute(select(u.c.amount).where(u.c.receipt == receipt, u.c.docstatus == 1))), Decimal(0))
    rows = db.conn().execute(select(p.c.total_amount, p.c.payment_date).where(p.c.refund_receipt == receipt, p.c.purpose == 'Customer Refund', p.c.docstatus == 1)).all()
    refunded = sum((Decimal(str(a or 0)) for a, _ in rows), Decimal(0))
    left = Decimal(str(row[1])) - applied
    status = 'Held' if refunded == 0 else ('Fully Refunded' if refunded >= left else 'Partially Refunded')
    db.conn().execute(update(t).where(t.c.name == row[0]).values(applied_amount=applied, refunded_amount=refunded, status=status, refund_date=max((d for _, d in rows), default=None)))
