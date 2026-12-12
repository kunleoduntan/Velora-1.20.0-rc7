from datetime import date
from decimal import Decimal, ROUND_HALF_UP
import json,re
from velora import Document,get_doc,throw
from .controls import amount

def key(v): return str(v or '').strip().casefold()
def day(v):
    try: return date.fromisoformat(str(v))
    except ValueError: throw('Invalid date')
DOCTYPE_ALIASES = {'Discount Curve': 'Actuarial Discount Curve', 'Claim Settlement Proposal': 'Claim Settlement Proposal', 'Underwriting Review': 'Underwriting Review', 'Regulatory Return Checklist': 'Insurer Regulatory Return', 'Contract Change': 'Policy Amendment', 'Underwriting Case': 'Underwriting Case', 'Discount Point': 'Actuarial Discount Point', 'Rating Table': 'Premium Rating Table', 'Beneficiary Share': 'Beneficiary Share', 'Reinsurance Recovery Estimate': 'Reinsurance Recovery Estimate', 'Mortality Rate': 'Mortality Rate', 'Life Product Terms': 'Life Product Terms', 'Product': 'Underwriting Product', 'Group Life Estimate': 'Group Life Estimate', 'Beneficiary Nomination': 'Beneficiary Nomination', 'Commission Estimate': 'Underwriting Commission Estimate', 'Operational Follow Up': 'Policy Operational Follow Up', 'Reinsurance Cession Estimate': 'Reinsurance Cession Estimate', 'Rating Factor': 'Premium Rating Factor', 'Product Version': 'Underwriting Product Version', 'Version Factor': 'Product Version Factor', 'Initial Measurement Estimate': 'IFRS 17 Initial Measurement', 'Measurement Group': 'IFRS 17 Contract Group', 'Customer Service Request': 'Policy Service Request', 'Risk Assessment': 'Underwriting Risk Assessment', 'Reinsurance Agreement': 'Reinsurance Agreement', 'Reinsurer': 'Reinsurer', 'Group Life Member': 'Group Life Member', 'Premium Instalment': 'Premium Instalment', 'Mortality Table': 'Mortality Table', 'Loss Claim': 'Loss Claim', 'Coinsurance Share': 'Coinsurance Share', 'Claims Development Estimate': 'Claims Development Estimate', 'Version Coverage': 'Product Version Coverage', 'Quotation Cover': 'Quotation Coverage', 'Class': 'Class of Business', 'Underwriting Authority': 'Underwriting Authority', 'Contract': 'Policy Contract', 'Balance Reconciliation Review': 'Policy Balance Reconciliation', 'Claims Development Cell': 'Claims Development Cell', 'Claim Assessment': 'Claim Assessment', 'Life Premium Estimate': 'Life Premium Estimate', 'Contract Coverage': 'Policy Coverage', 'Annuity Estimate': 'Annuity Estimate', 'Solvency Scenario': 'Solvency Scenario', 'Product Coverage': 'Product Coverage', 'Coinsurance Arrangement': 'Coinsurance Arrangement', 'Claim Reserve Proposal': 'Claim Reserve Proposal', 'Quotation': 'Underwriting Quotation', 'Profile': 'Insurer Profile', 'Quotation Factor': 'Quotation Rating Factor', 'Policy Loan Estimate': 'Policy Loan Estimate', 'Measurement Cashflow': 'IFRS 17 Measurement Cashflow', 'Life Benefit Estimate': 'Life Benefit Estimate', 'Distribution Partner': 'Underwriting Distribution Partner', 'Claim Recovery Estimate': 'Claim Recovery Estimate', 'Loss Notification': 'Loss Notification', 'Premium Schedule': 'Premium Schedule', 'Commission Estimate Summary': 'Underwriting Commission Estimate Summary', 'Reinsurance Estimate Summary': 'Reinsurance Estimate Summary', 'Reconciliation Review Summary': 'Policy Reconciliation Review Summary', 'Contract Preparation Summary': 'Policy Contract Preparation Summary', 'Life Estimate Summary': 'Life Estimate Summary', 'Quotation Summary': 'Underwriting Quotation Summary', 'Product Configuration Summary': 'Underwriting Product Configuration Summary', 'Regulatory Return Preparation Summary': 'Insurer Regulatory Return Preparation Summary', 'Operational Follow Up Summary': 'Policy Operational Follow Up Summary', 'Distribution Partner Summary': 'Underwriting Distribution Partner Summary', 'Loss Notification Summary': 'Loss Notification Summary', 'Customer Service Summary': 'Policy Service Summary', 'Solvency Scenario Summary': 'Solvency Scenario Summary', 'Measurement Scenario Summary': 'IFRS 17 Measurement Scenario Summary', 'Actuarial Discount Curve': 'Actuarial Discount Curve', 'Insurer Regulatory Return': 'Insurer Regulatory Return', 'Policy Amendment': 'Policy Amendment', 'Actuarial Discount Point': 'Actuarial Discount Point', 'Premium Rating Table': 'Premium Rating Table', 'Underwriting Product': 'Underwriting Product', 'Underwriting Commission Estimate': 'Underwriting Commission Estimate', 'Policy Operational Follow Up': 'Policy Operational Follow Up', 'Premium Rating Factor': 'Premium Rating Factor', 'Underwriting Product Version': 'Underwriting Product Version', 'Product Version Factor': 'Product Version Factor', 'IFRS 17 Initial Measurement': 'IFRS 17 Initial Measurement', 'IFRS 17 Contract Group': 'IFRS 17 Contract Group', 'Policy Service Request': 'Policy Service Request', 'Underwriting Risk Assessment': 'Underwriting Risk Assessment', 'Product Version Coverage': 'Product Version Coverage', 'Quotation Coverage': 'Quotation Coverage', 'Class of Business': 'Class of Business', 'Policy Contract': 'Policy Contract', 'Policy Balance Reconciliation': 'Policy Balance Reconciliation', 'Policy Coverage': 'Policy Coverage', 'Underwriting Quotation': 'Underwriting Quotation', 'Insurer Profile': 'Insurer Profile', 'Quotation Rating Factor': 'Quotation Rating Factor', 'IFRS 17 Measurement Cashflow': 'IFRS 17 Measurement Cashflow', 'Underwriting Distribution Partner': 'Underwriting Distribution Partner', 'Underwriting Commission Estimate Summary': 'Underwriting Commission Estimate Summary', 'Policy Reconciliation Review Summary': 'Policy Reconciliation Review Summary', 'Policy Contract Preparation Summary': 'Policy Contract Preparation Summary', 'Underwriting Quotation Summary': 'Underwriting Quotation Summary', 'Underwriting Product Configuration Summary': 'Underwriting Product Configuration Summary', 'Insurer Regulatory Return Preparation Summary': 'Insurer Regulatory Return Preparation Summary', 'Policy Operational Follow Up Summary': 'Policy Operational Follow Up Summary', 'Underwriting Distribution Partner Summary': 'Underwriting Distribution Partner Summary', 'Policy Service Summary': 'Policy Service Summary', 'IFRS 17 Measurement Scenario Summary': 'IFRS 17 Measurement Scenario Summary'}
UNDERWRITING_KINDS = {'Actuarial Discount Curve': 'Discount Curve', 'Claim Settlement Proposal': 'Claim Settlement Proposal', 'Underwriting Review': 'Underwriting Review', 'Insurer Regulatory Return': 'Regulatory Return Checklist', 'Policy Amendment': 'Contract Change', 'Underwriting Case': 'Underwriting Case', 'Actuarial Discount Point': 'Discount Point', 'Premium Rating Table': 'Rating Table', 'Beneficiary Share': 'Beneficiary Share', 'Reinsurance Recovery Estimate': 'Reinsurance Recovery Estimate', 'Mortality Rate': 'Mortality Rate', 'Life Product Terms': 'Life Product Terms', 'Underwriting Product': 'Product', 'Group Life Estimate': 'Group Life Estimate', 'Beneficiary Nomination': 'Beneficiary Nomination', 'Underwriting Commission Estimate': 'Commission Estimate', 'Policy Operational Follow Up': 'Operational Follow Up', 'Reinsurance Cession Estimate': 'Reinsurance Cession Estimate', 'Premium Rating Factor': 'Rating Factor', 'Underwriting Product Version': 'Product Version', 'Product Version Factor': 'Version Factor', 'IFRS 17 Initial Measurement': 'Initial Measurement Estimate', 'IFRS 17 Contract Group': 'Measurement Group', 'Policy Service Request': 'Customer Service Request', 'Underwriting Risk Assessment': 'Risk Assessment', 'Reinsurance Agreement': 'Reinsurance Agreement', 'Reinsurer': 'Reinsurer', 'Group Life Member': 'Group Life Member', 'Premium Instalment': 'Premium Instalment', 'Mortality Table': 'Mortality Table', 'Loss Claim': 'Loss Claim', 'Coinsurance Share': 'Coinsurance Share', 'Claims Development Estimate': 'Claims Development Estimate', 'Product Version Coverage': 'Version Coverage', 'Quotation Coverage': 'Quotation Cover', 'Class of Business': 'Class', 'Underwriting Authority': 'Underwriting Authority', 'Policy Contract': 'Contract', 'Policy Balance Reconciliation': 'Balance Reconciliation Review', 'Claims Development Cell': 'Claims Development Cell', 'Claim Assessment': 'Claim Assessment', 'Life Premium Estimate': 'Life Premium Estimate', 'Policy Coverage': 'Contract Coverage', 'Annuity Estimate': 'Annuity Estimate', 'Solvency Scenario': 'Solvency Scenario', 'Product Coverage': 'Product Coverage', 'Coinsurance Arrangement': 'Coinsurance Arrangement', 'Claim Reserve Proposal': 'Claim Reserve Proposal', 'Underwriting Quotation': 'Quotation', 'Insurer Profile': 'Profile', 'Quotation Rating Factor': 'Quotation Factor', 'Policy Loan Estimate': 'Policy Loan Estimate', 'IFRS 17 Measurement Cashflow': 'Measurement Cashflow', 'Life Benefit Estimate': 'Life Benefit Estimate', 'Underwriting Distribution Partner': 'Distribution Partner', 'Claim Recovery Estimate': 'Claim Recovery Estimate', 'Loss Notification': 'Loss Notification', 'Premium Schedule': 'Premium Schedule', 'Underwriting Commission Estimate Summary': 'Commission Estimate Summary', 'Reinsurance Estimate Summary': 'Reinsurance Estimate Summary', 'Policy Reconciliation Review Summary': 'Reconciliation Review Summary', 'Policy Contract Preparation Summary': 'Contract Preparation Summary', 'Life Estimate Summary': 'Life Estimate Summary', 'Underwriting Quotation Summary': 'Quotation Summary', 'Underwriting Product Configuration Summary': 'Product Configuration Summary', 'Insurer Regulatory Return Preparation Summary': 'Regulatory Return Preparation Summary', 'Policy Operational Follow Up Summary': 'Operational Follow Up Summary', 'Underwriting Distribution Partner Summary': 'Distribution Partner Summary', 'Loss Notification Summary': 'Loss Notification Summary', 'Policy Service Summary': 'Customer Service Summary', 'Solvency Scenario Summary': 'Solvency Scenario Summary', 'IFRS 17 Measurement Scenario Summary': 'Measurement Scenario Summary'}

def linked(kind,name):
    d=get_doc(DOCTYPE_ALIASES.get(kind, kind),name)
    d.check_permission('read')
    return d

def money(v): return v.quantize(Decimal('.01'),rounding=ROUND_HALF_UP)

class UnderwritingDocument(Document):
    def validate(self):
        kind=UNDERWRITING_KINDS.get(self.doctype, self.doctype)
        if kind=='Product Version' and not self.is_new():
            previous=get_doc(self.doctype,self.name)
            for field in ('insurance_product','insurance_class','insurance_profile','effective_from','effective_to','currency','release_evidence'):
                if self.get(field)!=previous.get(field):throw('Product version terms are immutable; create a new version')
            for field in ('coverages','factors'):
                def contents(doc):
                    return [{f.fieldname:r.get(f.fieldname) for f in r.meta.value_fields} for r in (doc.get(field) or [])]
                if contents(self)!=contents(previous):throw('Product version terms are immutable; create a new version')
        if kind in ('Quotation','Risk Assessment','Underwriting Authority','Underwriting Case') and not self.is_new():
            throw('Preserved preliminary record; create a new record for revisions')
        if kind=='Product Version':
            p=linked('Underwriting Product',self.insurance_product)
            c=linked('Class of Business',self.insurance_class)
            profile=linked('Insurer Profile',self.insurance_profile)
            if profile.business_type not in (c.business_type,'Composite Insurance') or (profile.business_type=='Composite Insurance' and c.business_type=='Reinsurance'):throw('Class not allowed by insurance profile')
            if key(p.class_of_business)!=key(c.class_code):throw('Product class code must match insurance class')
            if day(self.effective_to)<day(self.effective_from):throw('Invalid effective period')
            self.currency=p.currency
            seen=set()
            for row in self.coverages or []:
                k=key(row.coverage_name)
                if not k or k in seen:throw('Duplicate or blank coverage')
                seen.add(k)
                amount(row.base_premium_rate,'premium rate')
                limit=amount(row.maximum_sum_insured,'coverage limit')
                if limit<=0 or amount(row.deductible,'deductible')>limit:throw('Invalid coverage limit or deductible')
            if not seen:throw('Coverage required')
            seen=set()
            for row in self.factors or []:
                k=(key(row.factor_name),key(row.factor_value))
                if not all(k) or k in seen:throw('Duplicate or blank rating factor')
                seen.add(k)
                if row.rate_adjustment_type not in ('Loading','Discount'):throw('Invalid rating factor type')
                amount(row.rate_adjustment_percent,'adjustment',100 if row.rate_adjustment_type=='Discount' else None)
        elif kind=='Quotation':
            v=linked('Product Version',self.product_version)
            if v.docstatus==2:throw('Cancelled product version cannot be quoted')
            if not day(v.effective_from)<=day(self.quotation_date)<=day(self.valid_till)<=day(v.effective_to):throw('Quotation dates outside product version')
            terms={key(r.coverage_name):r for r in v.coverages}; seen=set(); base=Decimal(0); detail=[]
            for row in self.covers or []:
                k=key(row.coverage_name)
                if k in seen or k not in terms:throw('Unknown or duplicate coverage')
                seen.add(k); t=terms[k]; value=amount(row.sum_insured,'sum insured',amount(t.maximum_sum_insured,'limit'))
                if value<=0:throw('Positive sum insured required')
                premium=money(value*amount(t.base_premium_rate,'rate')/100);row.base_premium=float(premium);base+=premium
                detail.append(dict(coverage=t.coverage_name,sum_insured=str(value),rate=str(t.base_premium_rate),premium=str(premium)))
            if not seen or any(r.is_mandatory and k not in seen for k,r in terms.items()):throw('Mandatory coverage missing')
            factors={(key(r.factor_name),key(r.factor_value)):r for r in v.factors or []}; used=set(); adjustment=Decimal(0); chosen=[]
            for row in self.selected_factors or []:
                k=(key(row.factor_name),key(row.factor_value))
                if k not in factors or k[0] in used:throw('Unknown or duplicate rating factor')
                used.add(k[0]); t=factors[k]; n=amount(t.rate_adjustment_percent,'adjustment'); adjustment+=n if t.rate_adjustment_type=='Loading' else -n
                chosen.append(dict(name=t.factor_name,value=t.factor_value,type=t.rate_adjustment_type,percent=str(n)))
            if used!={k[0] for k in factors}:throw('Select one value for each configured rating factor')
            if adjustment<=-100:throw('Net discount must be less than 100 percent')
            self.currency=v.currency;self.gross_premium=float(money(base*(1+adjustment/100)))
            self.calculation_basis=json.dumps(dict(version=v.name,coverages=detail,factors=chosen,base=str(base),net_adjustment=str(adjustment),method='additive adjustment; two decimal places; excludes taxes and levies'))
        elif kind=='Risk Assessment':
            q=linked('Quotation',self.quotation)
            if day(self.assessment_date)<day(q.quotation_date):throw('Assessment predates quotation')
            amount(self.risk_score,'risk score',100)
        elif kind=='Underwriting Authority':
            linked('Class of Business',self.insurance_class)
            if not re.fullmatch('[A-Z]{3}',str(self.currency)):throw('Invalid currency')
            if amount(self.maximum_sum_insured,'authority limit')<=0:throw('Positive limit required')
        elif kind=='Underwriting Case':
            q=linked('Quotation',self.quotation);v=linked('Product Version',q.product_version);r=linked('Risk Assessment',self.risk_assessment);a=linked('Underwriting Authority',self.authority)
            if r.quotation!=q.name or a.insurance_class!=v.insurance_class or a.currency!=q.currency:throw('Inconsistent underwriting references')
            self.authority_exceeded=int(sum(amount(x.sum_insured,'sum insured') for x in q.covers)>amount(a.maximum_sum_insured,'authority limit'))
            if self.authority_exceeded and not key(self.referral_reason):throw('Referral reason required')
    def before_submit(self):
        if self.doctype!='Underwriting Product Version':throw('Submission not supported')
        from velora import workflows
        wf=workflows.document_workflow(self.doctype,self.name)
        if not key(self.release_evidence):throw('Documented product release evidence required')
        if not wf or wf.get('status')!='Completed' or not wf.get('locked') or not wf.get('submit_ready') or not wf.get('history') or wf.get('state_field')!='workflow_state' or wf.get('state')!=self.workflow_state:
            throw('Product release requires completed, locked and submission-authorised native workflow')
    def before_cancel(self):
        if self.doctype!='Underwriting Product Version':throw('Cancellation not supported')
        if not key(getattr(self.flags,'cancellation_reason',None)) or self.flags.cancellation_reason=='No reason supplied':throw('Product withdrawal reason required')
        previous=get_doc(self.doctype,self.name)
        # Cancellation must not accept changes to the preserved terms.
        for f in self.meta.value_fields:
            if self.get(f.fieldname)!=previous.get(f.fieldname):throw('Cannot change product terms during withdrawal')
        for f in self.meta.table_fields:
            if [[r.get(x.fieldname) for x in r.meta.value_fields] for r in self.get(f.fieldname) or []]!=[[r.get(x.fieldname) for x in r.meta.value_fields] for r in previous.get(f.fieldname) or []]:throw('Cannot change coverage or rating during withdrawal')
    def before_delete(self):throw('Deletion disabled for preliminary underwriting records')
