"""Restricted full-premium advance collection; ERP owns cash posting."""
from datetime import date
from sqlalchemy import select, func
from velora import Document, db, get_doc, new_doc, throw, workflows
from velora.db.tables import get_table
from velora.meta.registry import registry
from .underwriting import day, key
from .controls import amount
SOURCE='Premium Advance Collection'

def require_workflow(doc):
    wf=workflows.document_workflow(doc.doctype,doc.name)
    if not wf or wf.get('status')!='Completed' or not wf.get('locked') or not wf.get('submit_ready') or not wf.get('history') or wf.get('state_field')!='workflow_state' or wf.get('state')!=doc.workflow_state:
        throw('Completed, locked native approval workflow required')

def lock(doctype,name):
    t=get_table(doctype)
    if not db.conn().execute(select(t.c.name).where(t.c.name==name).with_for_update()).scalar():throw(f'{doctype} not found')

def erp_ready():
    if 'velora_erp' not in registry.apps:throw('Premium advance collection requires VeloraERP in this company')
    from velora_erp.finance.source_documents import finance_settings
    if finance_settings()['base_currency']!='NGN':throw('This route supports NGN base currency only')

def receipts(source):
    t=get_table('Receipt')
    return db.conn().execute(select(t.c.name,t.c.docstatus,t.c.posting_batch).where(t.c.source_doctype==SOURCE,t.c.source_document==source,t.c.docstatus!=2)).all()

def check_reference(source, receipt_name=None):
    # Compare existing native receipts as well as this application's unique reference.
    # Does not replace reconciliation to the bank statement or prevent an unrelated
    # receipt entered directly through ERP later.
    t=get_table('Receipt')
    q=select(t.c.name).where(t.c.docstatus!=2,t.c.bank_account==source.bank_account,func.upper(func.trim(t.c.external_reference))==str(source.payment_reference).strip().upper())
    if receipt_name:q=q.where(t.c.name!=receipt_name)
    # The generated active receipt is not a duplicate when validating its own source.
    q=q.where(~((func.coalesce(t.c.source_doctype,'')==SOURCE)&(func.coalesce(t.c.source_document,'')==(source.name or ''))))
    if db.conn().execute(q.limit(1)).first():throw('An existing ERP Receipt already uses this bank payment reference')

def check_accounts(source):
    bank=get_doc('Bank Account',source.bank_account); acct=get_doc('Account',source.advance_liability_account)
    if bank.disabled or bank.currency!='NGN':throw('Select an active NGN bank account')
    if acct.disabled or acct.is_group or acct.is_control_account or acct.requires_party or acct.root_type!='Liability':throw('Select an active non-control premium advance liability account without party requirements')

def check_proposal(p):
    if p.docstatus!=0 or not p.underwriting_review:throw('A reviewed, unbound policy proposal is required')
    require_workflow(p)
    if not key(p.binding_evidence):throw('Documented binding and tax/levy review evidence required')
    r=get_doc('Underwriting Review',p.underwriting_review)
    if r.underwriting_case!=p.underwriting_case:throw('Underwriting review mismatch')
    require_workflow(r)
    q=get_doc('Underwriting Quotation',p.quotation);v=get_doc('Underwriting Product Version',q.product_version)
    if v.docstatus!=1 or p.currency!='NGN' or amount(p.quoted_premium,'premium')<=0:throw('A released product version and positive NGN premium are required')
    cls=get_doc('Class of Business',v.insurance_class)
    prod=get_doc('Underwriting Product',v.insurance_product)
    if cls.business_type!='General Insurance' or prod.product_type!='Motor':
        throw('The restricted issuance pilot supports general motor products only')
    if not day(v.effective_from)<=day(p.proposed_inception)<=day(v.effective_to):
        throw('Inception must be within the released version period')
    co=get_table('Coinsurance Arrangement')
    if db.conn().execute(select(co.c.name).where(co.c.insurance_contract==p.name,co.c.docstatus!=2).limit(1)).first():
        throw('Coinsurance contracts require the separate allocation and settlement lifecycle')
    return q

class PremiumAdvanceCollection(Document):
    def validate(self):
        erp_ready();lock('Policy Contract',self.policy_contract)
        p=get_doc('Policy Contract',self.policy_contract);q=check_proposal(p);lock('Underwriting Quotation',q.name)
        if not day(q.quotation_date)<=day(self.receipt_date)<=min(day(p.proposed_inception),date.today()):throw('Advance date must be within quotation-to-inception period and cannot be future dated')
        if not key(self.payment_reference) or not key(self.collection_evidence):throw('Payment reference and collection evidence required')
        self.payment_reference=str(self.payment_reference).strip().upper()
        from .accounting_settings import resolve_accounts, resolve_bank
        resolve_accounts(self, {'advance_liability_account': 'premium_advance_account'})
        resolve_bank(self, 'collection_bank_account')
        check_accounts(self);check_reference(self);self.currency=p.currency;self.premium_amount=p.quoted_premium;self.quotation=q.name
        if not self.is_new():
            old=get_doc(self.doctype,self.name)
            if any(self.get(f.fieldname)!=old.get(f.fieldname) for f in self.meta.value_fields if f.fieldname!='workflow_state'):throw('Collection evidence and terms are immutable')
        t=get_table(SOURCE)
        if db.conn().execute(select(t.c.name).where(t.c.quotation==q.name,t.c.docstatus!=2,t.c.name!=(self.name or '')).limit(1)).first():throw('An active premium advance collection already exists for this quotation')
    def before_submit(self):require_workflow(self)
    def on_submit(self):
        p=get_doc('Policy Contract',self.policy_contract)
        new_doc('Receipt',receipt_date=self.receipt_date,posting_date=self.receipt_date,purpose='Other Receipt',currency='NGN',exchange_rate=1,payment_method='Bank Transfer',bank_account=self.bank_account,source_doctype=self.doctype,source_document=self.name,external_reference=self.payment_reference,received_from=p.policyholder_name,narration=f'Premium advance pending contract accounting: {self.name}',lines=[dict(account=self.advance_liability_account,entry_side='Credit',amount=self.premium_amount)]).insert()
    def before_cancel(self):
        lock('Policy Contract',self.policy_contract)
        if get_doc('Policy Contract',self.policy_contract).docstatus==1 or receipts(self.name):throw('Cancel or delete the ERP receipt first; bound policy cancellation is not enabled')
        if not key(getattr(self.flags,'cancellation_reason',None)) or self.flags.cancellation_reason=='No reason supplied':throw('Cancellation reason required')
        old=get_doc(self.doctype,self.name)
        if any(self.get(f.fieldname)!=old.get(f.fieldname) for f in self.meta.value_fields):throw('Cannot change collection evidence during cancellation')
    def before_delete(self):throw('Preserve collection records for audit')

def validate_advance_receipt(doc,source,event):
    get_doc(SOURCE,source.name);lock('Policy Contract',source.policy_contract);p=get_doc('Policy Contract',source.policy_contract)
    if p.docstatus==1 or (p.docstatus==2 and p.bound_receipt):throw('Receipt is locked by a bound or historically rescinded policy; genuine receipts are preserved')
    if event!='cancel':check_proposal(p);check_accounts(source);check_reference(source,doc.name)
    if (doc.purpose!='Other Receipt' or doc.currency!='NGN' or amount(doc.exchange_rate,'exchange rate')!=1 or day(doc.receipt_date)!=day(source.receipt_date) or day(doc.posting_date)!=day(source.receipt_date) or doc.bank_account!=source.bank_account or doc.external_reference!=source.payment_reference or doc.payment_method!='Bank Transfer' or doc.received_from!=p.policyholder_name):throw('Receipt header differs from approved premium advance source')
    if any(doc.get(k) for k in ('is_shared_cost','distribution_rule','is_amortised_cost','recognition_account','amortisation_start_date','amortisation_end_date','party_type','customer','supplier','employee','transaction_type','transfer_reference','batch_source_row')):
        throw('Advance receipts cannot include shared-cost, amortisation, party, transfer or batch adjustments')
    if doc.value_date and day(doc.value_date)!=day(source.receipt_date):throw('Receipt value date must match the source date')
    if len(doc.lines)!=1:throw('Receipt must contain exactly the authorised advance liability line')
    l=doc.lines[0]
    if l.account!=source.advance_liability_account or l.entry_side!='Credit' or amount(l.amount,'receipt amount')!=amount(source.premium_amount,'premium') or l.party_type or l.party or l.invoice_reference or amount(l.allocation_amount or 0,'allocation'):throw('Receipt line differs from approved premium advance source')

    if any(l.get(k) for k in ('tax_code','tax_rate','taxable_amount','tax_amount','tax_jurisdiction','settlement_reference','cost_centre','business_unit','dimensions')):
        throw('Tax, settlement and dimension adjustments are outside the authorised advance posting')
