"""Native non-financial operational controls; no industry application dependencies."""
from velora import Document, get_doc, throw, db
from velora.db.tables import get_table
from sqlalchemy import select
from decimal import Decimal, InvalidOperation
from nexestate.transactions import amount, active


def required(doc, *fields):
    if any(not doc.get(f) for f in fields): throw('Required operational evidence: '+', '.join(fields))


def number(v):
    try: d=Decimal(str(v if v is not None else 0))
    except (InvalidOperation, ValueError): throw('Invalid reading')
    if not d.is_finite() or d<0: throw('Invalid reading')
    return d

class ProtectedMaster(Document):
    def before_delete(self): throw('Deletion disabled; preserve operational history')

class Facility(ProtectedMaster):
    def validate(self):
        required(self,'facility_name','estate','facility_type','status')
        get_doc('Estate',self.estate)
        if self.assets: throw('Asset integration is not qualified')
        if not self.is_new() and get_doc(self.doctype,self.name).estate!=self.estate: throw('Facility estate cannot change')

class Complaint(ProtectedMaster):
    def validate(self):
        required(self,'property','category','priority','status','description')
        get_doc('Property',self.property); get_doc('Complaint Category',self.category)
        if self.is_confidential: throw('Confidential complaint permissions not qualified')
        if self.is_anonymous and (self.complainant_name or self.complainant_contact): throw('Anonymous complaints cannot carry identity')
        if not self.is_anonymous: required(self,'complainant_name')
        if self.status in ('Resolved','Closed'): required(self,'resolution_notes')
        elif self.satisfaction_rating: throw('Rating requires resolution')
        if self.satisfaction_rating and str(self.satisfaction_rating) not in ('1','2','3','4','5'): throw('Invalid satisfaction rating')
        if not self.is_new():
            old=get_doc(self.doctype,self.name)
            if old.property!=self.property or old.is_anonymous!=self.is_anonymous: throw('Complaint identity cannot change')

class MaintenanceRequest(ProtectedMaster):
    def validate(self):
        required(self,'property','issue_type','priority','reported_date','description','status')
        get_doc('Property',self.property)
        if self.reported_by_tenant:
            get_doc('Tenant',self.reported_by_tenant)
            if not any(r['lease_start_date']<=self.reported_date<=r['lease_end_date'] for r in active('Lease Agreement',property=self.property,tenant=self.reported_by_tenant)): throw('Tenant has no eligible lease')
        if self.work_order or self.status!='Open': throw('Work order execution is not qualified')
        if not self.is_new() and get_doc(self.doctype,self.name).property!=self.property: throw('Request property cannot change')

class LegalCase(ProtectedMaster):
    def validate(self):
        required(self,'case_title','case_type','estate','status','filed_date','description')
        get_doc('Estate',self.estate)
        if self.property and get_doc('Property',self.property).estate!=self.estate: throw('Property estate mismatch')
        if self.debt_collection_case: throw('Debt recovery integration not qualified')
        if self.status in ('Resolved','Dismissed'): required(self,'outcome_notes')
        if not self.is_new() and get_doc(self.doctype,self.name).estate!=self.estate: throw('Case estate cannot change')

class InsurancePolicy(ProtectedMaster):
    def validate(self):
        required(self,'policy_number','policy_type','insurer','estate','status','start_date','expiry_date')
        get_doc('Estate',self.estate)
        if self.property and get_doc('Property',self.property).estate!=self.estate: throw('Property estate mismatch')
        if self.expiry_date<self.start_date or amount(self.coverage_amount)<=0: throw('Invalid coverage or dates')
        amount(self.premium_amount)
        if self.claims: throw('Claims processing not qualified')
        if not self.is_new() and get_doc(self.doctype,self.name).estate!=self.estate: throw('Policy estate cannot change')
