"""Source-linked life insurance scenarios; never binding or accounting events."""
from decimal import Decimal
from velora import Document, throw
from .underwriting import linked, day, key, money
from .claims import cash, required_text
from .controls import amount

D=Decimal

def integer(value,label,maximum):
    n=amount(value,label,maximum)
    if n!=n.to_integral_value():throw(f'{label} must be an integer')
    return int(n)

def life_version(name):
    v=linked('Product Version',name);c=linked('Class of Business',v.insurance_class)
    if c.business_type!='Life Assurance':throw('Life assurance class required')
    return v

def at_date(doc,date):
    if not day(doc.effective_from)<=date<=day(doc.effective_to):throw('Date outside effective period')

def terms_at(name,date):
    t=linked('Life Product Terms',name);v=life_version(t.product_version);at_date(v,date)
    m=linked('Mortality Table',t.mortality_table);at_date(m,date)
    return t,m,v

def mortality(m,age):
    age=integer(age,'age',120)
    row=next((r for r in m.rates if r.age==age),None)
    if row is None:throw('No documented mortality rate for age')
    return amount(row.annual_probability_percent,'annual probability',100)

def premium(t,m,age,benefit):
    b=cash(benefit,'death benefit')
    if b<=0:throw('Positive death benefit required')
    prob=mortality(m,age)
    expected=money(b*prob/100);loading=money(expected*amount(t.expense_loading_percent,'expense loading',1000)/100)
    return prob,expected,loading

def life_contract(name,version=None):
    c=linked('Contract',name);q=linked('Quotation',c.quotation);v=life_version(q.product_version)
    if version is not None and v.name!=version.name:throw('Contract and life terms mismatch')
    return c,v

class LifePreparation(Document):
    def validate(self):
        if not self.is_new():throw('Preserved scenario; create a new record for revisions')
        k=self.doctype;self.processing_status='Preparation only - no coverage, liability or payment'
        if k=='Mortality Table':
            required_text(self,'table_reference','evidence_reference')
            if day(self.effective_to)<day(self.effective_from):throw('Invalid table period')
            seen=set()
            for r in self.rates or []:
                age=integer(r.age,'age',120)
                if age in seen:throw('Duplicate age')
                seen.add(age);amount(r.annual_probability_percent,'mortality probability',100)
            if not seen:throw('Mortality rates required')
            return
        if k=='Life Product Terms':
            v=life_version(self.product_version);linked('Mortality Table',self.mortality_table)
            required_text(self,'evidence_reference');amount(self.expense_loading_percent,'expense loading',1000)
            if self.benefit_type not in ('Term Life','Group Term Life','Endowment','Annuity'):throw('Unsupported benefit type')
            self.currency=v.currency;return
        if k=='Beneficiary Nomination':
            life_contract(self.insurance_contract);required_text(self,'evidence_reference');seen=set();total=D(0)
            for r in self.nominees or []:
                required_text(r,'beneficiary_reference','relationship');ref=key(r.beneficiary_reference)
                if ref in seen:throw('Duplicate beneficiary')
                seen.add(ref);share=amount(r.share_percent,'beneficiary share',100)
                if share<=0:throw('Positive beneficiary share required')
                total+=share
            if total!=100:throw('Beneficiary shares must total 100 percent')
            return
        date=day(self.valuation_date);t,m,v=terms_at(self.life_terms,date);self.currency=v.currency
        if k=='Life Premium Estimate':
            if t.benefit_type!='Term Life':throw('Only annual term life scenario supported')
            prob,expected,loading=premium(t,m,self.age,self.death_benefit)
            self.mortality_probability_percent=float(prob);self.expected_claim_cost=float(expected);self.expense_loading=float(loading);self.estimated_annual_premium=float(expected+loading);return
        required_text(self,'evidence_reference')
        if k=='Group Life Estimate':
            if t.benefit_type!='Group Term Life':throw('Group term life terms required')
            seen=set();total=D(0)
            for r in self.members or []:
                ref=key(r.member_reference)
                if not ref or ref in seen:throw('Duplicate or blank member')
                seen.add(ref);_,expected,loading=premium(t,m,r.age,r.death_benefit);r.estimated_annual_premium=float(expected+loading);total+=expected+loading
            if not seen:throw('At least one member required')
            self.estimated_annual_premium=float(total);return
        if k=='Annuity Estimate':
            if t.benefit_type!='Annuity':throw('Annuity terms required')
            n=integer(self.payment_years,'payment years',100);payment=cash(self.annual_payment,'annual payment');rate=amount(self.discount_rate_percent,'discount rate',100)/100
            if not n or payment<=0:throw('Positive years and payment required')
            self.present_value=float(money(sum((payment/(1+rate)**i for i in range(1,n+1)),D(0))));self.processing_status='Fixed-term annual arrears scenario - not life-contingent';return
        c,_=life_contract(self.insurance_contract,v)
        if c.currency!=self.currency or not day(c.proposed_inception)<=date<=day(c.proposed_expiry):throw('Date or currency outside contract proposal')
        if k=='Life Benefit Estimate':
            cover=next((r for r in c.contract_coverages if key(r.coverage_name)==key(self.coverage_name)),None)
            if cover is None:throw('Coverage missing')
            limit=cash(cover.sum_insured,'coverage amount');value=cash(self.documented_cash_value,'documented cash value');charge=cash(self.documented_charge,'documented charge')
            if self.benefit_event=='Death':
                if value or charge or t.benefit_type not in ('Term Life','Group Term Life','Endowment'):throw('Death scenario uses selected coverage amount only')
                benefit=limit
            elif self.benefit_event in ('Maturity','Surrender'):
                if t.benefit_type!='Endowment' or value>limit or charge>value:throw('Invalid supported cash value or charge')
                if self.benefit_event=='Maturity' and date!=day(c.proposed_expiry):throw('Maturity date must match proposed expiry')
                benefit=value-charge
            else:throw('Unsupported benefit event')
            self.estimated_benefit=float(benefit);return
        if k=='Policy Loan Estimate':
            if t.benefit_type!='Endowment':throw('Cash-value product terms required')
            value=cash(self.documented_eligible_cash_value,'eligible cash value');pct=amount(self.maximum_advance_percent,'advance percentage',100);principal=cash(self.requested_principal,'principal');rate=amount(self.annual_interest_percent,'interest rate',100)
            maximum=money(value*pct/100)
            if principal<=0 or principal>maximum:throw('Requested principal exceeds scenario eligibility')
            self.maximum_loan=float(maximum);self.illustrative_annual_interest=float(money(principal*rate/100));return
        throw('Unsupported life scenario')
    def before_delete(self):throw('Deletion disabled for preserved life scenarios')
