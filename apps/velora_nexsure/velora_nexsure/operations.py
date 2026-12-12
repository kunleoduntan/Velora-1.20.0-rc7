"""Non-binding distribution and dated operational follow-up records."""
from velora import Document, throw
from .underwriting import day, linked, money
from .controls import amount
from .claims import required_text, cash

class Operations(Document):
    def validate(self):
        if not self.is_new(): throw('Preserved record; create a new record for revisions')
        k=self.doctype
        if k=='Underwriting Distribution Partner':
            required_text(self,'partner_name','appointment_reference')
            if day(self.effective_from)>day(self.effective_to): throw('Invalid appointment period')
        elif k=='Underwriting Commission Estimate':
            c=linked('Contract',self.insurance_contract)
            p=linked('Distribution Partner',self.distribution_partner)
            required_text(self,'agreement_reference')
            when=day(self.calculation_date)
            if not day(p.effective_from)<=when<=day(p.effective_to): throw('Appointment not effective')
            if not day(c.proposed_inception)<=when<=day(c.proposed_expiry): throw('Date outside proposed contract')
            rate=amount(self.commission_percent,'commission rate',100)
            basis=cash(c.quoted_premium,'quoted premium')
            self.currency=c.currency; self.premium_basis=float(basis)
            self.estimated_commission=float(money(basis*rate/100))
            self.processing_status='Estimate only - not earned or payable'
        elif k=='Policy Service Request':
            linked('Contract',self.insurance_contract)
            required_text(self,'request_reference','description')
            if day(self.request_date)>day(self.due_date): throw('Due date precedes request')
            self.processing_status='Intake only - not resolved'
        elif k=='Policy Operational Follow Up':
            if self.source_category=='Renewal':
                due=day(linked('Contract',self.source_reference).proposed_expiry)
            elif self.source_category=='Claim':
                due=day(linked('Loss Notification',self.source_reference).notification_date)
            elif self.source_category=='Regulatory':
                due=day(linked('Regulatory Return Checklist',self.source_reference).due_date)
            else: throw('Unsupported source category')
            self.reference_date=due; self.days_until_reference=(due-day(self.review_date)).days
            if self.source_category=='Claim': self.processing_status='Notification date reference only'
            elif self.days_until_reference<0: self.processing_status='Reference date passed - completion unverified'
            elif self.days_until_reference==0: self.processing_status='Reference date today - completion unverified'
            else: self.processing_status='Upcoming reference date'
        else: throw('Unsupported operational record')
    def before_delete(self): throw('Deletion disabled for preserved records')
