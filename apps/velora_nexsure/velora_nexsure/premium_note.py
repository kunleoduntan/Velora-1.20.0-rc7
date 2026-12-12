"""Commercial notes for the supported direct untaxed premium-advance route.

No second financial posting, no receivable recognition, no broker/agent or tax
assumptions. The financial authority remains the actual Receipt/Return Premium.
"""
from datetime import date
from velora import Document, get_doc, throw
from .underwriting import day
from .premium_collection import lock, require_workflow, check_proposal
from .transaction_closure import rows, positive, check_unchanged
from .claims import required_text

NOTE = 'Premium Note'

class PremiumNote(Document):
    def validate(self):
        lock('Policy Contract', self.policy_contract)
        p = get_doc('Policy Contract', self.policy_contract)
        p.check_permission('read')
        required_text(self, 'evidence_reference')
        if self.note_type not in ('Original Debit Note','Return Premium Credit Note'):
            throw('Select a supported premium note type')
        if any(x['docstatus'] != 2 and x['name'] != self.name for x in rows(NOTE,policy_contract=p.name,note_type=self.note_type)):
            throw('An active premium note of this type already exists')
        q = get_doc('Underwriting Quotation',p.quotation)
        v = get_doc('Underwriting Product Version',q.product_version)
        profile = get_doc('Insurer Profile',v.insurance_profile)
        from . import return_premium as rp
        self.insurer_name = profile.profile_name
        self.insurer_licence_reference = profile.licence_reference
        self.policyholder = p.policyholder_name
        self.currency = p.currency
        self.quotation = q.name
        if self.note_type == 'Original Debit Note':
            if p.docstatus != 0 or self.return_premium:
                throw('Original debit note requires an approved unbound proposal')
            check_proposal(p)
            if not day(q.quotation_date) <= day(self.transaction_date) <= min(day(q.valid_till),date.today()):
                throw('Debit note date must be within quotation validity')
            if any(x['docstatus'] != 2 for dt in ('Underwriting Commission Estimate','Reinsurance Cession Estimate','Coinsurance Arrangement') for x in rows(dt,insurance_contract=p.name)):
                throw('Distribution and participation notes require a separate financial route')
            if not self.confirm_direct_untaxed:
                throw('Confirm documented direct, untaxed premium terms')
            self.amount = positive(p.quoted_premium,'approved premium')
            self.original_debit_note = None
            self.financial_reference = None
        else:
            if not self.return_premium:
                throw('Select the approved Return Premium')
            source = get_doc(rp.RETURN,self.return_premium)
            source.check_permission('read')
            if source.policy_contract != p.name:
                throw('Return premium belongs to another policy')
            self.amount = rp.payment_source(source)
            if not day(source.transaction_date) <= day(self.transaction_date) <= rp.today():
                throw('Credit note date must follow effective termination and not be future dated')
            originals = rows(NOTE,policy_contract=p.name,note_type='Original Debit Note',docstatus=1)
            if len(originals)>1:
                throw('Duplicate original debit notes require investigation')
            self.original_debit_note = originals[0]['name'] if originals else None
            self.financial_reference = source.posting_batch
            self.confirm_direct_untaxed = 1
        check_unchanged(self)

    def before_submit(self):
        require_workflow(self)
        from . import return_premium as rp
        if day(self.transaction_date) != (date.today() if self.note_type=='Original Debit Note' else rp.today()):
            throw('Submit the note on its issue date')

    def before_cancel(self):
        throw('Preserve issued commercial note; correction/reissue requires a separately controlled route')

    def before_delete(self):
        if self.docstatus != 0:
            throw('Preserve issued commercial note evidence')


def register(filters):
    from velora.reporting.model import Column, ReportBuilder
    from .operational_reports import submitted_rows
    fields=['name','note_type','policy_contract','policyholder','transaction_date','amount','return_premium','original_debit_note','financial_reference']
    cols=[Column('name','Note'),Column('note_type','Type'),Column('policy_contract','Policy'),Column('policyholder','Policyholder'),Column('transaction_date','Issue Date','Date'),Column('amount','Document Amount','Currency'),Column('return_premium','Return Premium'),Column('original_debit_note','Original Debit Note'),Column('financial_reference','Source Posting Batch')]
    rb=ReportBuilder('Premium Note Register',cols,currency='NGN')
    for row in submitted_rows(NOTE,fields,filters):
        rb.row(row,links={'name':{'doctype':NOTE,'name':row['name']}})
    return rb.build(notes=['Commercial documentation only. No independent postings or receivable balances. Debit and credit note amounts must not be added together as revenue.'])
