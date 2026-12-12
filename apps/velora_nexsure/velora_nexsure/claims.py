"""Non-binding claims intake and estimates. No coverage confirmation or accounting effects."""
from decimal import Decimal
from datetime import date
from sqlalchemy import select, func
from velora import db
from velora.db.tables import get_table
from .premium_collection import lock
from velora import Document, throw
from .underwriting import linked, day, key, money
from .controls import amount

def cash(value, label):
    n=amount(value,label)
    if money(n)!=n: throw(f'{label} must have at most two decimal places')
    return n

def required_text(doc,*fields):
    for field in fields:
        if not key(doc.get(field)): throw(f'{field} required')

class ClaimsPreparation(Document):
    def validate(self):
        if not self.is_new(): throw('Preserved estimate; create a new record for revisions')
        k=self.doctype
        if k=='Loss Notification':
            c=linked('Contract',self.insurance_contract)
            lock(c.doctype,c.name)
            c=linked('Contract',self.insurance_contract)
            required_text(self,'loss_description','external_reference','coverage_name')
            loss=day(self.loss_date)
            if day(self.notification_date)<loss: throw('Notification must not precede loss')
            if not day(c.proposed_inception)<=loss<=day(c.proposed_expiry): throw('Loss outside proposed contract period')
            if not any(key(r.coverage_name)==key(self.coverage_name) for r in c.contract_coverages): throw('Coverage not in contract proposal')
            t=get_table(k)
            ref=str(self.external_reference).strip()
            if db.conn().execute(select(t.c.name).where(t.c.insurance_contract==c.name,func.lower(func.trim(t.c.external_reference))==ref.lower(),t.c.docstatus!=2).limit(1)).first():throw('Duplicate loss reference for policy')
            self.external_reference=ref
            self.currency=c.currency;self.eligibility_status='Unverified - no binding coverage'
            if c.docstatus==2:throw('Cancelled policy cannot accept new loss intake')
            if c.docstatus==1:
                from .return_premium import check_loss_date
                check_loss_date(c.name, loss)
                if day(self.notification_date)>date.today():throw('Notification cannot be future dated for issued policies')
                if not c.bound_on or loss<day(c.bound_on):throw('Loss precedes binding date')
                self.eligibility_status='Issued policy dates matched - coverage review pending'
            return
        if k=='Loss Claim':
            n=linked('Loss Notification',self.loss_notification)
            required_text(self,'claimant_name'); cash(self.claimed_amount,'claimed amount')
            lock(n.doctype,n.name)
            t=get_table(k)
            if db.conn().execute(select(t.c.name).where(t.c.loss_notification==n.name,t.c.docstatus!=2).limit(1)).first():throw('A claim already exists for this notification')
            self.currency=n.currency;self.claim_status='Unverified claim - not admitted'
            return
        if k=='Claim Assessment':
            c=linked('Loss Claim',self.loss_claim);n=linked('Loss Notification',c.loss_notification);p=linked('Contract',n.insurance_contract)
            required_text(self,'assessor_name','evidence_reference','assessment_notes')
            if day(self.assessment_date)<day(n.notification_date):throw('Assessment must follow notification')
            cover=next((r for r in p.contract_coverages if key(r.coverage_name)==key(n.coverage_name)),None)
            if cover is None:throw('Coverage missing')
            limit=cash(cover.sum_insured,'coverage limit');deductible=cash(cover.deductible,'deductible')
            loss=cash(self.assessed_loss,'assessed loss')
            if loss>cash(c.claimed_amount,'claimed amount'):throw('Assessed loss exceeds claim amount; revise claim evidence')
            self.coverage_limit=float(limit);self.deductible=float(deductible)
            self.estimated_indemnity=float(min(limit,max(Decimal(0),loss-deductible)))
            self.currency=c.currency;self.assessment_status='Illustrative estimate - exclusions and eligibility not adjudicated'
            return
        a=linked('Claim Assessment',self.claim_assessment);self.currency=a.currency
        cap=cash(a.estimated_indemnity,'estimated indemnity')
        if k=='Claim Reserve Proposal':
            required_text(self,'reason')
            if day(self.reserve_date)<day(a.assessment_date):throw('Reserve date before assessment')
            if cash(self.proposed_reserve,'proposed reserve')>cap:throw('Proposal exceeds estimated indemnity')
            self.reserve_status='Proposal only - no reserve movement'
        elif k=='Claim Settlement Proposal':
            if day(self.settlement_date)<day(a.assessment_date):throw('Settlement date before assessment')
            value=cash(self.proposed_amount,'proposed settlement')
            if value<=0 or value>cap:throw('Settlement outside estimated indemnity')
            if self.settlement_type=='Final' and value!=cap:throw('Final estimate must equal estimated indemnity')
            if self.settlement_type=='Partial' and value>=cap:throw('Partial estimate must be below estimated indemnity')
            self.settlement_status='Independent proposal only - no payment or cumulative settlement'
        elif k=='Claim Recovery Estimate':
            required_text(self,'counterparty','evidence_reference')
            cash(self.estimated_recovery,'estimated recovery')
            self.recovery_status='Estimate only - no recognised recovery'
        else:throw('Unsupported claims record')
    def before_delete(self):throw('Deletion disabled for preserved estimates')
