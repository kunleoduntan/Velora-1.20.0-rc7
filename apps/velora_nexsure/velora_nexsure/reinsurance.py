"""Independent non-binding outward reinsurance estimates; no accounting or capacity commitments."""
import re
from decimal import Decimal
from velora import Document, throw
from .underwriting import linked, day, money
from .claims import cash, required_text
from .controls import amount

class ReinsurancePreparation(Document):
    def validate(self):
        if not self.is_new(): throw('Preserved estimate or agreement; create a revision')
        self.processing_status='Preparation only - no binding or posting'
        k=self.doctype
        if k=='Reinsurer':
            required_text(self,'reinsurer_name','registration_reference','country')
            return
        if k=='Reinsurance Agreement':
            linked('Reinsurer',self.reinsurer);linked('Class of Business',self.insurance_class)
            required_text(self,'agreement_reference')
            if not re.fullmatch('[A-Z]{3}',str(self.agreement_currency)):throw('Invalid agreement currency')
            if day(self.effective_to)<day(self.effective_from):throw('Invalid agreement period')
            share=amount(self.share_percent,'share',100);comm=amount(self.commission_percent,'commission',100)
            attachment=cash(self.attachment,'attachment');limit=cash(self.layer_limit,'layer limit')
            if self.agreement_type=='Per Risk Excess of Loss':
                if share or comm or limit<=0:throw('Layer requires positive limit and zero proportional rates')
            elif self.agreement_type in ('Quota Share','Facultative Proportional'):
                if share<=0 or attachment or limit:throw('Proportional agreement requires share and no layer')
            else:throw('Unsupported agreement type')
            return
        if k=='Reinsurance Cession Estimate':
            g=linked('Reinsurance Agreement',self.agreement);c=linked('Contract',self.insurance_contract)
            q=linked('Quotation',c.quotation);v=linked('Product Version',q.product_version)
            required_text(self,'evidence_reference')
            if g.insurance_class!=v.insurance_class or g.agreement_currency!=c.currency:throw('Class or currency mismatch')
            if not day(g.effective_from)<=day(c.proposed_inception)<=day(c.proposed_expiry)<=day(g.effective_to):throw('Contract outside agreement period')
            self.currency=c.currency
            premium=cash(c.quoted_premium,'premium')
            if g.agreement_type=='Per Risk Excess of Loss':
                # Treaty premium requires separately supported contractual pricing, not a percentage of direct premium.
                self.ceded_premium=None;self.retained_premium=None;self.ceding_commission=None
                self.processing_status='Layer scenario only - premium not calculated'
            else:
                ceded=money(premium*amount(g.share_percent,'share',100)/100)
                self.ceded_premium=float(ceded);self.retained_premium=float(premium-ceded)
                self.ceding_commission=float(money(ceded*amount(g.commission_percent,'commission',100)/100))
            return
        if k=='Reinsurance Recovery Estimate':
            e=linked('Reinsurance Cession Estimate',self.cession_estimate);g=linked('Reinsurance Agreement',e.agreement)
            a=linked('Claim Assessment',self.claim_assessment);c=linked('Loss Claim',a.loss_claim);n=linked('Loss Notification',c.loss_notification)
            if n.insurance_contract!=e.insurance_contract or a.currency!=e.currency:throw('Claim does not match cession')
            value=cash(a.estimated_indemnity,'estimated indemnity')
            if g.agreement_type=='Per Risk Excess of Loss':
                recovery=min(cash(g.layer_limit,'limit'),max(Decimal(0),value-cash(g.attachment,'attachment')))
            else:recovery=money(value*amount(g.share_percent,'share',100)/100)
            self.currency=e.currency;self.estimated_recovery=float(recovery);self.retained_indemnity=float(value-recovery)
            return
        throw('Unsupported reinsurance record')
    def before_delete(self):throw('Deletion disabled for preserved estimates')
