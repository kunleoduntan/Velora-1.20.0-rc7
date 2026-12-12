from decimal import Decimal
from velora import Document, get_doc, throw

class StagedDocument(Document):
    def validate(self):
        throw('NexEstate: transaction is not yet qualified for native execution.')
    def before_submit(self):
        self.validate()
    def before_cancel(self):
        self.validate()
    def before_delete(self):
        self.validate()

class EstateMaster(Document):
    def validate(self):
        dt=self.doctype
        # This alpha supports property master setup only. Related operational data is blocked.
        if not self.is_new():
            previous=get_doc(dt,self.name)
            for key in ('estate','phase','zone','street','building','floor'):
                if self.meta.get_field(key) and self.get(key)!=previous.get(key): throw('Hierarchy changes require a qualified transfer procedure')
        for field in self.meta.fields:
            if field.read_only and field.fieldname!='status' and self.get(field.fieldname) not in (None,'',0,[],False):
                throw('Unqualified field: '+field.fieldname)
        if dt=='Estate':
            for key,bound in [('latitude',90),('longitude',180)]:
                val=self.get(key)
                if val is not None and not -bound<=val<=bound: throw('Invalid '+key)
        for field in ('phase','zone','street','building','floor'):
            val=self.get(field)
            if not val: continue
            other=get_doc('Estate '+field.title(),val)
            if field=='floor':
                if not self.get('building') or other.get('building')!=self.get('building'): throw('Floor must belong to selected building')
            elif dt!='Estate Floor' and self.get('estate')!=other.get('estate'): throw('Related record must belong to the same estate')
            upstream={'zone':'phase','street':'zone','building':'street'}.get(field)
            if upstream and self.get(upstream) and other.get(upstream)!=self.get(upstream): throw('Inconsistent estate hierarchy')
        for field in ('number_of_floors','land_size_sqm','building_size_sqm','number_of_rooms','bedrooms','bathrooms','parking_spaces'):
            v=self.get(field)
            if v is not None and (not Decimal(str(v)).is_finite() or v<0): throw('Invalid '+field)
        if dt=='Landlord':
            for key in ('management_fee_percent','agency_commission_percent'):
                value=Decimal(str(self.get(key) or 0))
                if not value.is_finite() or not 0<=value<=100: throw('Invalid commission percentage')
        if dt=='Tenant' and self.get('status') not in ('Prospect','Applicant'):
            throw('Tenant approval and occupancy are not qualified')
        if dt=='Property Lead':
            if not (self.get('email') or self.get('phone_number')): throw('Contact required')
            if self.get('status')=='Converted': throw('Lead conversion is not qualified')
            if not 0<=Decimal(str(self.get('score') or 0))<=100: throw('Invalid lead score')
        if dt=='Property':
            if self.get('status') not in (None,'','Available'): throw('Property transactions are not qualified')
            for k in ('current_owner','owner_type','current_valuation','last_valuation_date','ownership_type','documents','valuations','ownership_log','occupancy_log'):
                if self.get(k): throw('Property ownership and valuation records are not qualified')
            self.status='Available'
    def before_delete(self):
        throw('Master deletion is disabled in this alpha')
