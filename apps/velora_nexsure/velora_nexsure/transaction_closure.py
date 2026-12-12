"""Restricted operational motor/NGN closure using native ERP posting and cash services.

No separate ledger. A rescission is a full pre-inception refund; mid-term
termination and any liability already measured elsewhere require another route.
"""
from datetime import date
from decimal import Decimal
from sqlalchemy import select, update, func
from velora import Document, db, get_doc, new_doc, throw
from velora.db.tables import get_table
from .premium_collection import erp_ready, lock, require_workflow, receipts, SOURCE
from .underwriting import day, key
from .claims import cash, required_text

REFUND = 'Policy Premium Refund'
ADMISSION = 'Claim Admission'
DISBURSEMENT = 'Claim Disbursement'
MOVEMENT = 'Claim Reserve Movement'


def rows(dt, **where):
    t = get_table(dt)
    return db.conn().execute(select(t).where(*(t.c[k] == v for k, v in where.items()))).mappings().all()


def live_payments(dt, name):
    return [r for r in rows('Payment', source_doctype=dt, source_document=name) if r['docstatus'] != 2]


def positive(value, label):
    n = cash(value, label)
    if n <= 0:
        throw(f'{label} must be positive')
    return n


def account(name, root):
    a = get_doc('Account', name)
    if a.disabled or a.is_group or a.is_control_account or a.requires_party or a.root_type != root:
        throw(f'An active non-control {root} account without party requirements is required')
    return a


def bank(name):
    b = get_doc('Bank Account', name)
    if b.disabled or b.currency != 'NGN':
        throw('An active NGN bank account is required')
    return b


def active_posting(dt, name, posting_batch=None):
    batches = rows('Financial Posting Batch', source_doctype=dt, source_name=name, docstatus=1)
    if len(batches) != 1 or (posting_batch and batches[0]['name'] != posting_batch):
        throw('Exactly one matching active financial posting is required')
    return batches[0]


def posted_pair(dt, name, batch, debit_account, credit_account, value):
    b = active_posting(dt, name, batch)
    v = positive(value, 'posted amount')
    ledger = rows('Account Ledger Record', posting_batch=b['name'])
    actual = sorted((r['account'], cash(r['base_debit'], 'ledger debit'), cash(r['base_credit'], 'ledger credit')) for r in ledger)
    expected = sorted([(debit_account, v, Decimal(0)), (credit_account, Decimal(0), v)])
    if actual != expected or any(r['currency'] != 'NGN' or r['base_currency'] != 'NGN' or r['source_doctype'] != dt or r['source_name'] != name or cash(r['debit'], 'ledger debit') != cash(r['base_debit'], 'base debit') or cash(r['credit'], 'ledger credit') != cash(r['base_credit'], 'base credit') for r in ledger):
        throw('Active ledger entries differ from the authorised source posting')
    return b


def check_unchanged(doc, maintained=()):
    if not doc.is_new():
        old = get_doc(doc.doctype, doc.name)
        if any(doc.get(f.fieldname) != old.get(f.fieldname) for f in doc.meta.value_fields
               if f.fieldname not in ('workflow_state', *maintained)):
            throw('Approved transaction terms and evidence are immutable')


def source_date(d, minimum):
    when = day(d.transaction_date)
    if not day(minimum) <= when <= date.today():
        throw('Transaction date must be on or after the source date and cannot be future dated')
    return when


def payment_reference(d):
    required_text(d, 'payment_reference', 'evidence_reference')
    d.payment_reference = str(d.payment_reference).strip().upper()
    lock('Bank Account', d.bank_account)
    t = get_table('Payment')
    q = select(t.c.name).where(t.c.docstatus != 2, t.c.bank_account == d.bank_account,
        func.upper(func.trim(t.c.external_reference)) == d.payment_reference,
        ~((func.coalesce(t.c.source_doctype, '') == d.doctype) &
          (func.coalesce(t.c.source_document, '') == (d.name or ''))))
    if db.conn().execute(q.limit(1)).first():
        throw('An active ERP Payment already uses this bank reference')


def refund_basis(d, *, allow_cancelled=False):
    lock('Policy Contract', d.policy_contract)
    p = get_doc('Policy Contract', d.policy_contract)
    if p.docstatus != 1 and not (allow_cancelled and p.docstatus == 2):
        throw('An issued policy is required')
    if not p.bound_on or not p.bound_receipt or p.currency != 'NGN':
        throw('Only a posted NGN full-advance policy is supported')
    if not allow_cancelled and date.today() >= day(p.proposed_inception):
        throw('Full rescission is permitted only before coverage starts; mid-term cancellation is not supported')
    if rows('Loss Notification', insurance_contract=p.name):
        throw('A policy with loss notifications cannot use full pre-inception rescission')
    collection = rows(SOURCE, policy_contract=p.name, docstatus=1)
    if len(collection) != 1:
        throw('Exactly one original advance collection required')
    c = get_doc(SOURCE, collection[0]['name'])
    rs = receipts(c.name)
    if len(rs) != 1 or rs[0].name != p.bound_receipt or rs[0].docstatus != 1 or not rs[0].posting_batch:
        throw('The original receipt must remain posted')
    r = get_doc('Receipt', p.bound_receipt)
    if r.bank_account != c.bank_account or r.purpose != 'Other Receipt' or len(r.lines) != 1:
        throw('Original receipt differs from advance collection')
    l = r.lines[0]
    if l.account != c.advance_liability_account or l.entry_side != 'Credit' or cash(l.amount, 'original advance') != cash(c.premium_amount, 'collection') or cash(c.premium_amount, 'collection') != cash(p.quoted_premium, 'policy premium'):
        throw('Original advance does not reconcile to policy premium')
    if r.cash_account != bank(c.bank_account).gl_account:
        throw('Original receipt bank mapping has changed')
    posted_pair('Receipt', r.name, r.posting_batch, r.cash_account, c.advance_liability_account, c.premium_amount)
    other = [x for x in rows(REFUND, policy_contract=p.name) if x['docstatus'] != 2 and x['name'] != d.name]
    if other:
        throw('An active refund already exists for this policy')
    return p, c, r


class PolicyPremiumRefund(Document):
    def validate(self):
        erp_ready()
        p, c, r = refund_basis(self)
        source_date(self, max(day(p.bound_on), day(r.receipt_date)))
        if day(self.transaction_date) >= day(p.proposed_inception):
            throw('Refund must precede policy inception')
        required_text(self, 'reason', 'accounting_evidence', 'evidence_reference')
        # Only a documented unearned, unapplied advance; never calculate an earned-premium refund.
        account(c.advance_liability_account, 'Liability')
        bank(c.bank_account)
        from .accounting_settings import resolve_bank
        resolve_bank(self, 'collection_bank_account', fallback=c.bank_account)
        self.liability_account = c.advance_liability_account
        self.refund_amount = c.premium_amount
        self.beneficiary = p.policyholder_name
        self.original_receipt = r.name
        self.currency = 'NGN'
        payment_reference(self)
        check_unchanged(self, ('erp_payment', 'payment_status'))
        self.erp_payment = None
        self.payment_status = 'Awaiting approval'
    def before_submit(self):
        require_workflow(self)
    def on_submit(self):
        make_payment(self, self.refund_amount)
    def before_cancel(self):
        lock('Policy Contract', self.policy_contract)
        if get_doc('Policy Contract', self.policy_contract).docstatus != 1 or live_payments(self.doctype, self.name):
            throw('A completed refund/rescission is historical; remove an unposted payment before cancelling an unused authorisation')
        check_unchanged(self)
        self.payment_status = 'Cancelled'
    def before_delete(self):
        throw('Preserve refund evidence')


def verify_policy_cancellation(policy):
    # Called only by the native Policy Contract cancellation lifecycle. Exact
    # submitted source and posted payment are mandatory; the original receipt is preserved.
    if not key(getattr(policy.flags, 'cancellation_reason', None)) or policy.flags.cancellation_reason == 'No reason supplied':
        throw('Cancellation reason required')
    old = get_doc('Policy Contract', policy.name)
    if any(policy.get(f.fieldname) != old.get(f.fieldname) for f in policy.meta.value_fields):
        throw('Policy terms cannot be changed during cancellation')
    for f in policy.meta.table_fields:
        def content(doc):
            return [[r.get(x.fieldname) for x in r.meta.value_fields] for r in (doc.get(f.fieldname) or [])]
        if content(policy) != content(old):
            throw('Policy coverage cannot be changed during cancellation')
    approved = rows(REFUND, policy_contract=policy.name, docstatus=1)
    if len(approved) != 1:
        throw('Policy cancellation requires an approved posted full pre-inception refund')
    src = get_doc(REFUND, approved[0]['name'])
    p, c, r = refund_basis(src)
    ps = live_payments(REFUND, src.name)
    if len(ps) != 1 or ps[0]['docstatus'] != 1 or not ps[0]['posting_batch']:
        throw('Policy cancellation requires a posted refund Payment')
    posted_pair('Payment', ps[0]['name'], ps[0]['posting_batch'], c.advance_liability_account, bank(src.bank_account).gl_account, src.refund_amount)
    policy.coverage_status = 'Cancelled before inception - full premium refunded'


def claim_basis(d):
    a = get_doc('Claim Assessment', d.claim_assessment)
    c = get_doc('Loss Claim', a.loss_claim)
    n = get_doc('Loss Notification', c.loss_notification)
    lock('Policy Contract', n.insurance_contract)
    lock('Loss Claim', c.name)
    p = get_doc('Policy Contract', n.insurance_contract)
    if p.docstatus != 1 or p.currency != 'NGN' or c.currency != p.currency or a.currency != p.currency or not p.bound_on or not p.bound_receipt:
        throw('Claim admission requires a currently issued NGN policy')
    from .return_premium import check_loss_date
    check_loss_date(p.name, n.loss_date)
    if not day(p.proposed_inception) <= day(n.loss_date) <= day(p.proposed_expiry) or day(n.loss_date) < day(p.bound_on) or day(n.loss_date) > date.today() or day(n.notification_date) > date.today():
        throw('Loss is outside actual insured dates')
    q = get_doc('Underwriting Quotation', p.quotation)
    v = get_doc('Underwriting Product Version', q.product_version)
    product = get_doc('Underwriting Product', v.insurance_product)
    cls = get_doc('Class of Business', v.insurance_class)
    if product.product_type != 'Motor' or cls.business_type != 'General Insurance':
        throw('This restricted claim route supports general motor only')
    if any(x['docstatus'] != 2 for x in rows('Coinsurance Arrangement', insurance_contract=p.name)):
        throw('Coinsurance settlement is outside this route')
    if any(x['docstatus'] == 1 for x in rows(REFUND, policy_contract=p.name)):
        throw('A policy under approved rescission cannot admit claims')
    active_posting('Receipt', p.bound_receipt)
    return a, c, n, p


class ClaimAdmission(Document):
    def validate(self):
        erp_ready()
        a, c, n, p = claim_basis(self)
        required_text(self, 'coverage_evidence', 'accounting_evidence', 'policy_reference')
        source_date(self, a.assessment_date)
        if self.loss_claim and self.loss_claim != c.name:
            throw('Claim assessment does not belong to the selected loss claim')
        if self.policy_contract and self.policy_contract != p.name:
            throw('Claim assessment does not belong to the selected policy')
        self.loss_claim = c.name
        self.policy_contract = p.name
        self.coverage_name = n.coverage_name
        self.currency = 'NGN'
        # The approved assessment is the amount source. Only a NEW, separately
        # evidenced unpaid liability is permitted, never re-recognition of an IFRS reserve.
        cover = next((r for r in p.contract_coverages if key(r.coverage_name) == key(n.coverage_name)), None)
        if cover is None or cash(a.assessed_loss, 'assessed loss') > cash(c.claimed_amount, 'claimed amount'):
            throw('Assessment no longer reconciles to the insured coverage or claim')
        computed = min(cash(cover.sum_insured, 'coverage limit'), max(Decimal(0), cash(a.assessed_loss, 'assessed loss') - cash(cover.deductible, 'deductible')))
        if cash(a.estimated_indemnity, 'assessed indemnity') != computed:
            throw('Assessment no longer reconciles to policy deductible and limit')
        self.admitted_amount = positive(computed, 'assessed indemnity')
        if cash(self.previously_recognised_amount, 'previously recognised amount') != 0:
            throw('Existing recognised liabilities require a separate reserve utilisation route')
        from .accounting_settings import resolve_accounts
        resolve_accounts(self, {'expense_account': 'claims_expense_account', 'liability_account': 'claims_liability_account'})
        account(self.expense_account, 'Expense')
        account(self.liability_account, 'Liability')
        for x in rows(ADMISSION, policy_contract=p.name):
            if x['name'] != self.name and x['docstatus'] != 2 and (x['loss_claim'] == c.name or key(x['coverage_name']) == key(n.coverage_name)):
                throw('Only one active admission per policy coverage is allowed in this restricted route')
        check_unchanged(self, ('posting_batch', 'settled_amount', 'outstanding_amount', 'settlement_status'))
        self.posting_batch = None
        self.settled_amount = 0
        self.outstanding_amount = self.admitted_amount if self.docstatus == 1 else 0
        self.settlement_status = 'Unpaid' if self.docstatus == 1 else 'Draft - not recognised'
    def before_submit(self):
        require_workflow(self)
    def on_submit(self):
        from velora_erp.finance.adapters import post_source_document
        from velora_erp.finance.source_documents import persist_posting_batch_link
        batch = post_source_document(self, AdmissionAdapter())
        persist_posting_batch_link(self, batch)
        posted_pair(self.doctype, self.name, batch.name, self.expense_account, self.liability_account, self.admitted_amount)
        refresh_claim(self.name)
    def before_cancel(self):
        lock('Policy Contract', self.policy_contract)
        lock('Loss Claim', self.loss_claim)
        if any(x['docstatus'] != 2 for x in rows(MOVEMENT, claim_admission=self.name)):
            throw('Resolve reserve movements before admission cancellation')
        if any(x['docstatus'] != 2 for x in rows(DISBURSEMENT, claim_admission=self.name)):
            throw('Cancel unused disbursements and any erroneous payments first')
        check_unchanged(self)
        posted_pair(self.doctype, self.name, self.posting_batch, self.expense_account, self.liability_account, self.admitted_amount)
        if not key(getattr(self.flags, 'cancellation_reason', None)) or self.flags.cancellation_reason == 'No reason supplied':
            throw('Cancellation reason required')
        self.settled_amount = 0
        self.outstanding_amount = 0
        self.settlement_status = 'Cancelled'
        self.posting_batch = None
    def on_cancel(self):
        t = get_table('Loss Claim')
        db.conn().execute(update(t).where(t.c.name == self.loss_claim).values(claim_status='Unverified claim - admission cancelled'))
    def before_delete(self):
        throw('Preserve admission evidence')


class AdmissionAdapter:
    def build_posting(self, source):
        from velora_erp.finance.adapters import PostingInstruction, PostingLine
        n = positive(source.admitted_amount, 'admitted amount')
        return PostingInstruction(day(source.transaction_date), 'NGN', f'nexsure:claim-admission:{source.name}', (
            PostingLine(source.expense_account, debit=n, line_description=f'New admitted claim {source.loss_claim}'),
            PostingLine(source.liability_account, credit=n, line_description=f'New admitted claim {source.loss_claim}'),
        ), remarks=f'Approved incremental claim liability {source.name}')


def admission_for(d):
    a = get_doc(ADMISSION, d.claim_admission)
    lock('Policy Contract', a.policy_contract)
    lock('Loss Claim', a.loss_claim)
    a = get_doc(ADMISSION, d.claim_admission)
    if a.docstatus != 1 or get_doc('Policy Contract', a.policy_contract).docstatus != 1:
        throw('An active admitted claim on an issued policy is required')
    if not a.posting_batch:
        throw('Admitted claim requires its actual posting batch')
    posted_pair(ADMISSION, a.name, a.posting_batch, a.expense_account, a.liability_account, a.admitted_amount)
    return a


def signed_cash(value):
    try:
        n = Decimal(str(value))
    except Exception:
        throw('Invalid signed reserve movement')
    if not n.is_finite():
        throw('Invalid signed reserve movement')
    return -cash(-n, 'reserve movement') if n < 0 else cash(n, 'reserve movement')


def movement_order(row):
    return (day(row['transaction_date']), str(row['creation']), row['name'])


def reserve_total(a, exclude=None):
    total = positive(a.admitted_amount, 'initial admitted amount')
    for m in sorted(rows(MOVEMENT, claim_admission=a.name, docstatus=1), key=movement_order):
        if m['name'] == exclude:
            continue
        delta = signed_cash(m['movement_amount'])
        if delta == 0 or not m['posting_batch']:
            throw('Reserve movement is missing financial evidence')
        debit, credit = (a.expense_account, a.liability_account) if delta > 0 else (a.liability_account, a.expense_account)
        posted_pair(MOVEMENT, m['name'], m['posting_batch'], debit, credit, abs(delta))
        if cash(m['previous_reserve'], 'previous reserve') != total or cash(m['revised_reserve'], 'revised reserve') != total + delta:
            throw('Reserve movement chain does not reconcile')
        total += delta
    if total < 0:
        throw('Negative revised reserve')
    return total


def latest_reserve_date(a):
    return max([day(a.transaction_date)] + [day(m['transaction_date']) for m in rows(MOVEMENT, claim_admission=a.name, docstatus=1)])


class ClaimReserveMovement(Document):
    def validate(self):
        erp_ready()
        a = admission_for(self)
        assessment = get_doc('Claim Assessment', self.revised_assessment)
        if assessment.loss_claim != a.loss_claim or assessment.currency != a.currency or assessment.name == a.claim_assessment:
            throw('A new revised assessment for this claim and currency is required')
        current = reserve_total(a, self.name)
        prior = [m for m in rows(MOVEMENT, claim_admission=a.name) if m['docstatus'] != 2 and m['name'] != self.name]
        if any(m['revised_assessment'] == assessment.name for m in prior):
            throw('Revised assessment already used')
        if any(m['docstatus'] == 0 for m in prior):
            throw('Resolve existing draft reserve movement first')
        assessments = [get_doc('Claim Assessment', a.claim_assessment)] + [get_doc('Claim Assessment', m['revised_assessment']) for m in prior]
        if day(assessment.assessment_date) < max(day(x.assessment_date) for x in assessments):
            throw('Revised assessment predates earlier assessment')
        dates = [day(d['transaction_date']) for d in rows(DISBURSEMENT, claim_admission=a.name, docstatus=1)]
        source_date(self, max([latest_reserve_date(a), day(assessment.assessment_date)] + dates))
        required_text(self, 'reason', 'accounting_evidence', 'evidence_reference')
        p = get_doc('Policy Contract', a.policy_contract)
        claim = get_doc('Loss Claim', a.loss_claim)
        cover = next((r for r in p.contract_coverages if key(r.coverage_name) == key(a.coverage_name)), None)
        if cover is None or cash(assessment.assessed_loss, 'revised loss') > cash(claim.claimed_amount, 'claimed amount'):
            throw('Revised assessment exceeds claim or coverage is missing')
        target = min(cash(cover.sum_insured, 'limit'), max(Decimal(0), cash(assessment.assessed_loss, 'revised loss') - cash(cover.deductible, 'deductible')))
        if target != cash(assessment.estimated_indemnity, 'assessed indemnity'):
            throw('Revised assessment does not reconcile to contractual terms')
        if target < allocated(a):
            throw('Revised liability cannot be below authorised settlements')
        if target == current:
            throw('No change in recognised liability')
        self.previous_reserve = current
        self.revised_reserve = target
        self.movement_amount = target - current
        self.currency = a.currency
        self.expense_account = a.expense_account
        self.liability_account = a.liability_account
        account(a.expense_account, 'Expense'); account(a.liability_account, 'Liability')
        check_unchanged(self, ('posting_batch',))
        self.posting_batch = None
    def before_submit(self):
        require_workflow(self)
        if self.movement_amount < 0:
            from velora_erp.finance.engine import get_account_balance
            lock('Account', self.liability_account)
            if -get_account_balance(self.liability_account, as_of=day(self.transaction_date)) < abs(self.movement_amount):
                throw('Insufficient active liability for reserve release')
    def on_submit(self):
        from velora_erp.finance.adapters import post_source_document
        from velora_erp.finance.source_documents import persist_posting_batch_link
        batch = post_source_document(self, ReserveMovementAdapter())
        persist_posting_batch_link(self, batch)
        refresh_claim(self.claim_admission)
    def before_cancel(self):
        a = admission_for(self)
        check_unchanged(self)
        if not key(getattr(self.flags, 'cancellation_reason', None)) or self.flags.cancellation_reason == 'No reason supplied':
            throw('Cancellation reason required')
        others = [m for m in rows(MOVEMENT, claim_admission=a.name) if m['name'] != self.name and m['docstatus'] != 2]
        own = rows(MOVEMENT, name=self.name, docstatus=1)[0]
        if any(m['docstatus'] == 0 or movement_order(m) > movement_order(own) for m in others):
            throw('Cancel latest reserve movement first and resolve drafts')
        if reserve_total(a, self.name) < allocated(a):
            throw('Cancellation would leave insufficient authorised liability')
        reserve_total(a)
        if self.movement_amount > 0:
            from velora_erp.finance.engine import get_account_balance
            lock('Account', self.liability_account)
            if -get_account_balance(self.liability_account, as_of=date.today()) < self.movement_amount:
                throw('Insufficient active liability to cancel reserve increase')
        self.posting_batch = None
    def on_cancel(self):
        refresh_claim(self.claim_admission)
    def before_delete(self):
        throw('Preserve reserve movement evidence')


class ReserveMovementAdapter:
    def build_posting(self, source):
        from velora_erp.finance.adapters import PostingInstruction, PostingLine
        delta = signed_cash(source.movement_amount)
        debit, credit = (source.expense_account, source.liability_account) if delta > 0 else (source.liability_account, source.expense_account)
        n = positive(abs(delta), 'movement')
        return PostingInstruction(day(source.transaction_date), 'NGN', f'nexsure:reserve-movement:{source.name}', (
            PostingLine(debit, debit=n, line_description=f'Approved reserve movement {source.claim_admission}'),
            PostingLine(credit, credit=n, line_description=f'Approved reserve movement {source.claim_admission}'),
        ), remarks=f'Approved claim reserve movement {source.name}')


def allocated(a, exclude=None):
    # Reserve approved disbursements even if their Payments are still drafts.
    return sum((cash(x['settlement_amount'], 'authorised disbursement') for x in rows(DISBURSEMENT, claim_admission=a.name, docstatus=1) if x['name'] != exclude), Decimal(0))


class ClaimDisbursement(Document):
    def validate(self):
        erp_ready()
        a = admission_for(self)
        source_date(self, latest_reserve_date(a))
        value = positive(self.settlement_amount, 'settlement amount')
        remaining = reserve_total(a) - allocated(a, self.name)
        if value > remaining:
            throw('Settlement exceeds unallocated admitted liability')
        required_text(self, 'evidence_reference')
        self.liability_account = a.liability_account
        self.beneficiary = get_doc('Loss Claim', a.loss_claim).claimant_name
        self.currency = 'NGN'
        account(self.liability_account, 'Liability')
        from .accounting_settings import resolve_bank
        resolve_bank(self, 'claims_bank_account')
        bank(self.bank_account)
        payment_reference(self)
        check_unchanged(self, ('erp_payment', 'payment_status'))
        self.erp_payment = None
        self.payment_status = 'Awaiting approval'
    def before_submit(self):
        require_workflow(self)
    def on_submit(self):
        make_payment(self, self.settlement_amount)
    def before_cancel(self):
        admission_for(self)
        check_unchanged(self)
        if live_payments(self.doctype, self.name):
            throw('Cancel or delete the linked ERP Payment first')
        if not key(getattr(self.flags, 'cancellation_reason', None)) or self.flags.cancellation_reason == 'No reason supplied':
            throw('Cancellation reason required')
        self.payment_status = 'Cancelled'
    def before_delete(self):
        throw('Preserve disbursement evidence')


def make_payment(src, value):
    payment = new_doc('Payment', payment_date=src.transaction_date, posting_date=src.transaction_date,
            purpose='Other Payment', currency='NGN', exchange_rate=1, payment_method='Bank Transfer',
            bank_account=src.bank_account, source_doctype=src.doctype, source_document=src.name,
            external_reference=src.payment_reference, beneficiary=src.beneficiary,
            narration=f'{src.doctype}: {src.name}',
            lines=[dict(account=src.liability_account, entry_side='Debit', amount=value)]).insert()
    from velora_erp.finance.doctype._utils import db_update
    db_update(src, erp_payment=payment.name, payment_status='Awaiting ERP posting')


def validate_payment(doc, source, event):
    source = get_doc(source.doctype, source.name)
    if source.doctype == REFUND:
        if event == 'cancel':
            throw('Completed refund correction requires a separate controlled rescission correction; do not cancel genuine payments')
        p, c, r = refund_basis(source)
        if source.original_receipt != r.name or source.liability_account != c.advance_liability_account or cash(source.refund_amount, 'refund') != cash(c.premium_amount, 'premium'):
            throw('Refund source no longer reconciles to original receipt')
        value = source.refund_amount
    elif source.doctype == 'Return Premium':
        from .return_premium import payment_source
        value = payment_source(source)
    elif source.doctype == DISBURSEMENT:
        a = admission_for(source)
        if allocated(a) > reserve_total(a) or source.liability_account != a.liability_account:
            throw('Disbursement exceeds admitted liability or has invalid account')
        value = source.settlement_amount
    else:
        throw('Unsupported NexSure payment source')
    b = bank(source.bank_account)
    if event == 'cancel' and (not key(getattr(doc.flags, 'cancellation_reason', None)) or doc.flags.cancellation_reason == 'No reason supplied'):
        throw('Cancellation reason required for erroneous payment correction')
    if event != 'cancel':
        account(source.liability_account, 'Liability')
        payment_reference(source)
    if source.doctype == 'Return Premium':
        from .return_premium import today
        valid_dates = day(source.transaction_date) <= day(doc.payment_date) <= today() and day(doc.posting_date) == day(doc.payment_date)
    else:
        valid_dates = day(doc.payment_date) == day(source.transaction_date) and day(doc.posting_date) == day(source.transaction_date)
    if (doc.purpose != 'Other Payment' or doc.currency != 'NGN' or cash(doc.exchange_rate, 'exchange rate') != 1
        or not valid_dates
        or doc.bank_account != source.bank_account or doc.cash_account != b.gl_account or doc.external_reference != source.payment_reference
        or doc.payment_method != 'Bank Transfer' or doc.beneficiary != source.beneficiary):
        throw('Payment header differs from approved source')
    if any(doc.get(k) for k in ('is_shared_cost','distribution_rule','is_amortised_cost','recognition_account','amortisation_start_date','amortisation_end_date','party_type','customer','supplier','employee','transaction_type','transfer_reference','batch_source_row','refund_receipt','lease_reference','lease_due_date')):
        throw('Additional payment allocations and adjustments are not authorised')
    if doc.value_date and day(doc.value_date) != day(doc.payment_date):
        throw('Payment value date must match source date')
    if len(doc.lines) != 1:
        throw('Exactly one authorised liability line required')
    l = doc.lines[0]
    if l.account != source.liability_account or l.entry_side != 'Debit' or cash(l.amount, 'payment amount') != cash(value, 'approved amount') or any(l.get(k) for k in ('party_type','party','invoice_reference','allocation_amount','tax_code','tax_rate','taxable_amount','tax_amount','tax_jurisdiction','settlement_reference','cost_centre','business_unit','dimensions')):
        throw('Payment line differs from approved source')
    if event == 'submit':
        # A source-backed liability cannot be debited beyond its actual available GL credit.
        from velora_erp.finance.engine import get_account_balance
        lock('Account', source.liability_account)
        if -get_account_balance(source.liability_account, as_of=day(doc.posting_date)) < cash(value, 'approved amount'):
            throw('Insufficient active GL liability balance for this payment')


def refresh_claim(name):
    a = get_doc(ADMISSION, name)
    paid = Decimal(0)
    for d in rows(DISBURSEMENT, claim_admission=name, docstatus=1):
        for p in live_payments(DISBURSEMENT, d['name']):
            if p['docstatus'] == 1 and p['posting_batch']:
                if not p['cash_account']:
                    throw('Posted payment has no bank GL account')
                posted_pair('Payment', p['name'], p['posting_batch'], a.liability_account, p['cash_account'], d['settlement_amount'])
                paid += cash(d['settlement_amount'], 'paid amount')
    balance = reserve_total(a) - paid
    if balance < 0:
        throw('Paid claim exceeds admitted amount')
    state = 'Settled' if balance == 0 else ('Partially settled' if paid else 'Unpaid')
    t = get_table(ADMISSION)
    db.conn().execute(update(t).where(t.c.name == name).values(settled_amount=paid, outstanding_amount=balance, settlement_status=state))
    t = get_table('Loss Claim')
    db.conn().execute(update(t).where(t.c.name == a.loss_claim).values(claim_status=f'Admitted - {state.lower()}'))


def payment_submitted(doc):
    if doc.source_doctype == 'Return Premium':
        from .return_premium import payment_posted
        payment_posted(doc)
        return
    if doc.source_doctype not in (REFUND, DISBURSEMENT):
        return
    from velora_erp.finance.doctype._utils import db_update
    source = get_doc(doc.source_doctype, doc.source_document)
    db_update(source, erp_payment=doc.name, payment_status='Posted')
    if doc.source_doctype == REFUND:
        src = get_doc(REFUND, doc.source_document)
        p = get_doc('Policy Contract', src.policy_contract)
        p.cancel(reason=f'Full pre-inception refund {src.name}: {src.reason}')
    elif doc.source_doctype == DISBURSEMENT:
        refresh_claim(get_doc(DISBURSEMENT, doc.source_document).claim_admission)


def payment_cancelled(doc):
    if doc.source_doctype == 'Return Premium':
        from .return_premium import payment_removed
        payment_removed(doc)
        return
    if doc.source_doctype == DISBURSEMENT:
        from velora_erp.finance.doctype._utils import db_update
        source = get_doc(DISBURSEMENT, doc.source_document)
        db_update(source, erp_payment=doc.name, payment_status='Payment cancelled - replacement or authorisation cancellation required')
        refresh_claim(source.claim_admission)
