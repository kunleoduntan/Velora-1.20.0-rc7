"""Source-controlled return premium: restricted direct motor/NGN pilot.

Only a verified, wholly unapplied, source-attributed premium advance can be
reclassified. The general calculation functions do not authorise a posting.
"""
from datetime import date, timedelta
from decimal import Decimal
from velora import Document, db, get_doc, throw
from sqlalchemy import select, update
from velora.db.tables import get_table
from .claims import cash, required_text
from .underwriting import day, key, money
from .premium_collection import erp_ready, lock, require_workflow, receipts, SOURCE
from .transaction_closure import (rows, account, bank, positive, posted_pair,
    active_posting, check_unchanged, payment_reference, live_payments, make_payment)

RETURN = 'Return Premium'
ZERO = Decimal('0')


def today():
    return date.today()


def calculate_return(inception, expiry, effective, gross, retained_commission=0,
                     basis='Gross', *, original_taxable_base=0, original_vat=0,
                     taxable_return=0, tax_adjustment_authorised=False,
                     previous_vat_returned=0):
    """Inclusive policy end date; cancellation begins at start of effective day.

    Taxable return is a distinct source-derived component, not assumed to equal
    gross/net premium. Callers must independently establish contractual and tax
    eligibility, commission retention, prior adjustments and source balances.
    This helper is not a tax determination or an IFRS 17 valuation.
    """
    start, end, stop = map(day, (inception, expiry, effective))
    if end < start or not start <= stop <= end + timedelta(days=1):
        throw('Invalid policy period or effective cancellation date')
    gross = positive(gross, 'original gross premium')
    commission = cash(retained_commission, 'original retained commission')
    if commission > gross or basis not in ('Gross', 'Net'):
        throw('Invalid original commission or contractual refund basis')
    duration = (end - start).days + 1
    expired = (stop - start).days
    unexpired = duration - expired
    net = gross - commission
    eligible = gross if basis == 'Gross' else net
    gross_return = money(gross * unexpired / duration)
    net_return = money(net * unexpired / duration)
    principal = money(eligible * unexpired / duration)
    tax_base = cash(original_taxable_base, 'original taxable base')
    vat = cash(original_vat, 'original premium VAT')
    taxable = cash(taxable_return, 'source-backed taxable return')
    previous = cash(previous_vat_returned, 'previous VAT returns')
    if previous > vat or tax_base > gross or taxable > tax_base or (vat and not tax_base):
        throw('Tax component does not reconcile to original premium tax')
    if taxable > gross_return:
        throw('Taxable return exceeds unexpired gross premium')
    if vat and (not tax_adjustment_authorised or not taxable and principal):
        throw('Original VAT requires an authorised source-specific adjustment or a separate reviewed exclusion')
    if not vat and (taxable or previous):
        throw('No VAT was charged on this original premium component')
    vat_return = money(vat * taxable / tax_base) if vat else ZERO
    if vat_return + previous > vat:
        throw('VAT adjustment exceeds original VAT remaining')
    return dict(total_days=duration, expired_days=expired, unexpired_days=unexpired,
                original_gross=gross, retained_commission=commission, original_net=net,
                gross_return=gross_return, net_return=net_return, return_amount=principal,
                original_vat=vat, vat_adjustment=vat_return, refund_amount=principal+vat_return)


def termination_date(policy_name):
    """Authoritative commercial termination (not docstatus cancellation)."""
    matches = rows(RETURN, policy_contract=policy_name, docstatus=1)
    if len(matches) > 1:
        throw('Conflicting submitted return premiums; investigate')
    return day(matches[0]['effective_date']) if matches else None


def check_loss_date(policy_name, loss_date):
    stop = termination_date(policy_name)
    if stop and day(loss_date) >= stop:
        throw('Loss falls on or after effective policy termination')


def active_return(policy_name, exclude=None):
    return any(r['docstatus'] != 2 and r['name'] != exclude
               for r in rows(RETURN, policy_contract=policy_name))


def original_source(policy_name):
    p = get_doc('Policy Contract', policy_name)
    p.check_permission('read')
    if p.docstatus != 1 or p.currency != 'NGN' or not p.bound_on or not p.bound_receipt:
        throw('Return Premium requires a submitted, issued NGN policy with original receipt')
    q = get_doc('Underwriting Quotation', p.quotation)
    version = get_doc('Underwriting Product Version', q.product_version)
    cls = get_doc('Class of Business', version.insurance_class)
    product = get_doc('Underwriting Product', version.insurance_product)
    if cls.business_type != 'General Insurance' or product.product_type != 'Motor':
        throw('Operational return route is restricted to general motor policies')
    # Current issuance has no authoritative broker/agent, tax or participation
    # financial source. Do not turn a preliminary estimate into a real liability.
    for dt in ('Coinsurance Arrangement', 'Reinsurance Cession Estimate', 'Underwriting Commission Estimate'):
        if any(r['docstatus'] != 2 for r in rows(dt, insurance_contract=p.name)):
            throw(f'{dt} exists; this policy requires the separate participation/commission accounting route')
    if any(r['docstatus'] != 2 for r in rows('Policy Premium Refund', policy_contract=p.name)):
        throw('Existing refund authorisation must be resolved before a return premium')
    collections = rows(SOURCE, policy_contract=p.name, docstatus=1)
    if len(collections) != 1:
        throw('Exactly one submitted original premium advance required')
    c = get_doc(SOURCE, collections[0]['name'])
    rs = receipts(c.name)
    if len(rs) != 1 or rs[0].name != p.bound_receipt or rs[0].docstatus != 1 or not rs[0].posting_batch:
        throw('Original ERP Receipt must remain posted')
    r = get_doc('Receipt', p.bound_receipt)
    if r.purpose != 'Other Receipt' or r.bank_account != c.bank_account or r.currency != 'NGN' or len(r.lines) != 1:
        throw('Original receipt is outside the verified untaxed premium advance route')
    line = r.lines[0]
    value = positive(c.premium_amount, 'original advance')
    if (r.source_doctype != SOURCE or r.source_document != c.name or r.received_from != p.policyholder_name
            or r.cash_account != bank(c.bank_account).gl_account
            or line.account != c.advance_liability_account or line.entry_side != 'Credit'
            or cash(line.amount, 'receipt amount') != value or cash(p.quoted_premium, 'quoted premium') != value
            or any(line.get(k) for k in ('tax_code','tax_rate','taxable_amount','tax_amount','tax_jurisdiction','party','party_type','invoice_reference','allocation_amount','settlement_reference','cost_centre','business_unit','dimensions'))):
        throw('Original premium/receipt/tax evidence does not reconcile')
    posted_pair('Receipt', r.name, r.posting_batch, r.cash_account, c.advance_liability_account, value)
    profile = get_doc('Insurer Profile', version.insurance_profile)
    profile.check_permission('read')
    return p, c, r, profile


def reconcile_unapplied_advance(source, receipt, collection):
    """No assumed earned/LRC balance or arbitrary shared account availability."""
    account(collection.advance_liability_account, 'Liability')
    account(source.liability_account, 'Liability')
    if source.liability_account == collection.advance_liability_account:
        throw('Select a separate return premium payable account')
    for name in sorted((source.liability_account, collection.advance_liability_account)):
        lock('Account', name)
    advance = collection.advance_liability_account
    credits, debits, seen = {}, {}, set()
    for entry in rows('Account Ledger Record', account=advance):
        dt, name, batch = entry['source_doctype'], entry['source_name'], entry['posting_batch']
        if batch in seen:
            throw('Duplicate advance ledger movement')
        seen.add(batch)
        if dt == 'Receipt':
            r = get_doc('Receipt', name)
            if r.docstatus != 1 or r.source_doctype != SOURCE or not r.source_document:
                throw('Unattributed advance movement; reconcile before refund')
            c = get_doc(SOURCE, r.source_document)
            value = positive(c.premium_amount, 'original advance')
            if c.docstatus != 1 or c.advance_liability_account != advance or len(receipts(c.name)) != 1 or c.name in credits:
                throw('Advance receipt source does not reconcile')
            posted_pair(dt, name, batch, r.cash_account, advance, value)
            credits[c.name] = value
        elif dt == RETURN:
            other = get_doc(RETURN, name)
            c = get_doc(SOURCE, other.original_collection)
            if other.docstatus != 1 or other.advance_account != advance or c.policy_contract != other.policy_contract or c.advance_liability_account != advance:
                throw('Return source does not reconcile')
            value = positive(other.refund_amount, 'prior return')
            posted_pair(dt, name, batch, advance, other.liability_account, value)
            debits[c.name] = debits.get(c.name, ZERO) + value
        elif dt == 'Payment':
            pay = get_doc('Payment', name)
            if pay.docstatus != 1 or pay.source_doctype != 'Policy Premium Refund' or not pay.source_document:
                throw('Unattributed advance movement; reconcile before refund')
            other = get_doc('Policy Premium Refund', pay.source_document)
            matches = rows(SOURCE, policy_contract=other.policy_contract, docstatus=1)
            if len(matches) != 1 or other.docstatus != 1 or other.liability_account != advance or other.erp_payment != name or other.payment_status != 'Posted':
                throw('Rescission source does not reconcile')
            c = get_doc(SOURCE, matches[0]['name'])
            if c.advance_liability_account != advance or other.original_receipt != get_doc('Policy Contract', other.policy_contract).bound_receipt:
                throw('Rescission receipt does not reconcile')
            value = positive(other.refund_amount, 'prior rescission')
            posted_pair(dt, name, batch, advance, pay.cash_account, value)
            debits[c.name] = debits.get(c.name, ZERO) + value
        else:
            throw('Unattributed advance movement; reconcile before refund')
    if any(v > credits.get(k, ZERO) for k, v in debits.items()):
        throw('Advance movement exceeds its own original receipt')
    if credits.get(collection.name) != cash(collection.premium_amount, 'original advance') or debits.get(collection.name, ZERO) or receipt.posting_batch not in seen:
        throw('Original policy advance is not wholly unapplied')
    from velora_erp.finance.engine import get_account_balance
    if -get_account_balance(advance, as_of=day(source.transaction_date)) < cash(source.refund_amount, 'refund amount'):
        throw('Insufficient advance liability on effective date')


class ReturnPremium(Document):
    def validate(self):
        erp_ready()
        lock('Policy Contract', self.policy_contract)
        p, c, r, profile = original_source(self.policy_contract)
        if active_return(p.name, self.name):
            throw('An active Return Premium already exists for this policy')
        effective = day(self.effective_date)
        if not day(p.proposed_inception) < effective <= day(p.proposed_expiry) or effective < today():
            throw('Select a current or future mid-term cancellation date; no retrospective termination or pre-inception rescission in this route')
        if day(p.bound_on) > effective or day(r.receipt_date) > effective:
            throw('Cancellation cannot predate binding or original collection')
        required_text(self, 'reason', 'cancellation_evidence', 'claims_review_evidence',
                      'accounting_evidence', 'tax_review_evidence', 'direct_business_evidence')
        if not self.confirm_direct_untaxed_unapplied:
            throw('Confirm documented direct, untaxed, wholly unapplied premium and absence of other premium or risk adjustments')
        if any(x['docstatus'] != 2 for x in rows('Policy Contract', renewed_from=p.name)):
            throw('Resolve active successor policy before cancellation')
        # Prior eligible claims remain intact. A date-level policy cannot
        # retrospectively invalidate a same-day or later reported loss.
        losses = rows('Loss Notification', insurance_contract=p.name)
        if any(x['docstatus'] != 2 and day(x['loss_date']) >= effective for x in losses):
            throw('A reported loss falls on or after requested termination; review coverage before proceeding')
        self.insurer_name = profile.profile_name
        self.insurer_licence_reference = profile.licence_reference
        self.policyholder = p.policyholder_name
        self.beneficiary = p.policyholder_name
        self.currency = 'NGN'
        self.business_source = 'Direct'
        self.refund_basis = 'Gross'
        self.original_receipt = r.name
        self.original_collection = c.name
        self.advance_account = c.advance_liability_account
        from .accounting_settings import resolve_bank
        resolve_bank(self, 'collection_bank_account', fallback=c.bank_account)
        self.inception_date = p.proposed_inception
        self.expiry_date = p.proposed_expiry
        self.transaction_date = effective
        values = calculate_return(p.proposed_inception, p.proposed_expiry, effective, c.premium_amount)
        for k, v in values.items():
            self.set(k, v)
        positive(self.refund_amount, 'refund amount')
        import json
        active_losses = sorted((x for x in losses if x['docstatus'] != 2), key=lambda x: x['name'])
        self.existing_loss_count = len(active_losses)
        self.reviewed_loss_references = json.dumps([x['name'] for x in active_losses], ensure_ascii=False)
        self.payment_reference = str(self.payment_reference or '').strip().upper()
        payment_reference(self)
        from .accounting_settings import resolve_accounts
        resolve_accounts(self, {'liability_account': 'return_premium_payable_account'})
        reconcile_unapplied_advance(self, r, c)
        check_unchanged(self, ('posting_batch','erp_payment','payment_status','paid_amount','outstanding_amount'))
        self.posting_batch = None
        self.erp_payment = None
        self.payment_status = 'Draft - not recognised'
        self.paid_amount = ZERO
        self.outstanding_amount = ZERO

    def before_submit(self):
        require_workflow(self)
        if day(self.effective_date) != today():
            throw('Submit Return Premium on its actual effective date')
        # validate() is also run during native submit. Require the source's
        # existing approved terms and current actual source reconciliation.
        p, c, r, profile = original_source(self.policy_contract)
        reconcile_unapplied_advance(self, r, c)

    def on_submit(self):
        from velora_erp.finance.adapters import post_source_document
        from velora_erp.finance.source_documents import persist_posting_batch_link
        from velora_erp.finance.doctype._utils import db_update
        batch = post_source_document(self, ReturnPremiumAdapter())
        persist_posting_batch_link(self, batch)
        posted_pair(self.doctype, self.name, batch.name, self.advance_account, self.liability_account, self.refund_amount)
        # Commercial termination deliberately preserves submitted contract,
        # genuine receipt and all pre-termination claims and their liabilities.
        t = get_table('Policy Contract')
        db.conn().execute(update(t).where(t.c.name == self.policy_contract).values(
            coverage_status=f'Terminated from {day(self.effective_date).isoformat()} - {self.name}'))
        db_update(self, paid_amount=ZERO, outstanding_amount=self.refund_amount,
                  payment_status='Awaiting ERP posting')
        make_payment(self, self.refund_amount)

    def before_cancel(self):
        throw('Commercial termination is historical; an approved correction or reinstatement requires a separate controlled route')

    def before_delete(self):
        if self.docstatus != 0:
            throw('Preserve submitted return premium evidence')


class ReturnPremiumAdapter:
    def build_posting(self, source):
        from velora_erp.finance.adapters import PostingInstruction, PostingLine
        value = positive(source.refund_amount, 'return premium')
        return PostingInstruction(day(source.transaction_date), 'NGN', f'nexsure:return-premium:{source.name}', (
            PostingLine(source.advance_account, debit=value, line_description=f'Unapplied advance return {source.policy_contract}'),
            PostingLine(source.liability_account, credit=value, line_description=f'Refund payable {source.policy_contract}'),
        ), remarks=f'Approved return of verified unapplied premium advance {source.name}')


def payment_source(source):
    lock('Policy Contract', source.policy_contract)
    if source.docstatus != 1 or termination_date(source.policy_contract) != day(source.effective_date):
        throw('A submitted and effective Return Premium is required')
    if not source.posting_batch:
        throw('Return premium has no recognised payable')
    p = get_doc('Policy Contract', source.policy_contract)
    if p.docstatus != 1 or p.bound_receipt != source.original_receipt or p.policyholder_name != source.beneficiary:
        throw('Return Premium differs from original policy or beneficiary')
    active_posting('Receipt', source.original_receipt)
    posted_pair(RETURN, source.name, source.posting_batch, source.advance_account, source.liability_account, source.refund_amount)
    return source.refund_amount


def payment_posted(doc):
    from velora_erp.finance.doctype._utils import db_update
    source = get_doc(RETURN, doc.source_document)
    value = payment_source(source)
    posted_pair('Payment', doc.name, doc.posting_batch, source.liability_account, doc.cash_account, value)
    db_update(source, erp_payment=doc.name, payment_status='Posted', paid_amount=value, outstanding_amount=ZERO)


def payment_removed(doc):
    from velora_erp.finance.doctype._utils import db_update
    source = get_doc(RETURN, doc.source_document)
    value = payment_source(source)
    db_update(source, erp_payment=doc.name, payment_status='Payment cancelled - replacement required',
              paid_amount=ZERO, outstanding_amount=value)
