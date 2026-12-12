"""Native contract and billing controls. ERP owns all ledger postings."""
from calendar import monthrange
from datetime import date,timedelta
from decimal import Decimal
from sqlalchemy import select
from velora import Document, db, get_doc, new_doc, throw
from velora.db.tables import get_table
from velora.meta.registry import registry


def amount(v):
    try: d=Decimal(str(v or 0))
    except Exception: throw('Invalid amount')
    if not d.is_finite() or d<0 or d!=d.quantize(Decimal('.01')): throw('Invalid monetary amount')
    return d

def lock_property(name):
    p=get_doc('Property',name)
    t=get_table('Property')
    if not db.conn().execute(select(t.c.name).where(t.c.name==name).with_for_update()).scalar(): throw('Property missing')
    return p

def active(dt, **kw):
    t=get_table(dt); q=select(t).where(t.c.docstatus==1)
    for k,v in kw.items(): q=q.where(t.c[k]==v)
    return db.conn().execute(q).mappings().all()

def overlap(a,b,c,d): return a<=d and c<=b

def add_months(d,n):
    y,m=divmod(d.year*12+d.month-1+n,12)
    return date(y,m+1,min(d.day,monthrange(y,m+1)[1]))

def cycle_dates(lease):
    n={'Monthly':1,'Quarterly':3,'Biannual':6,'Annual':12,'Custom':lease.custom_cycle_months}.get(lease.billing_cycle)
    if not n or not 1<=n<=120: throw('Invalid billing cycle')
    start=lease.lease_start_date; end=lease.lease_end_date
    if not start or not end or end<start: throw('Invalid lease dates')
    result=[]
    for i in range(1201):
        d=add_months(start,i*n)
        if d>end:
            if d!=end+timedelta(days=1): throw('Partial billing periods require a reviewed proration rule')
            return result
        result.append(d)
    throw('Lease duration exceeds supported schedule')

class PropertyReservation(Document):
    def validate(self):
        lock_property(self.property); get_doc('Property Buyer',self.buyer)
        if not self.reservation_date or not self.expiry_date or self.expiry_date<self.reservation_date: throw('Invalid reservation dates')
        if amount(self.reservation_deposit): throw('Reservation deposit accounting not enabled')
        if self.lead: get_doc('Property Lead',self.lead)
        self.status='Active'
        if self.docstatus==1:
            for r in active('Property Reservation',property=self.property):
                if r['name']!=self.name and overlap(self.reservation_date,self.expiry_date,r['reservation_date'],r['expiry_date']): throw('Conflicting reservation')
            for r in active('Lease Agreement',property=self.property):
                if overlap(self.reservation_date,self.expiry_date,r['lease_start_date'],r['lease_end_date']): throw('Conflicting lease')
            if active('Sales Agreement',property=self.property) or active('Property Allocation',property=self.property): throw('Property already committed')
    def before_cancel(self):
        lock_property(self.property); self.status='Cancelled'

class LeaseAgreement(Document):
    def validate(self):
        lock_property(self.property); get_doc('Tenant',self.tenant)
        if self.landlord: get_doc('Landlord',self.landlord)
        if self.erp_customer or self.erp_revenue_account or self.ownership_evidence or self.tax_review_reason:
            if self.landlord or not registry.exists('Sales Invoice'): throw('ERP own-property mapping not eligible')
            if not all((self.erp_customer,self.erp_revenue_account,self.ownership_evidence,self.tax_review_reason)): throw('Complete all ERP lease mappings')
            c=get_doc('Customer',self.erp_customer); a=get_doc('Account',self.erp_revenue_account)
            if c.disabled or a.root_type!='Income' or a.is_group or a.is_control_account or a.disabled: throw('Invalid ERP mapping')
        if amount(self.rent_amount)<=0: throw('Positive rent required')
        if self.escalation_rule:
            from nexestate.escalation import STEP_MONTHS
            if get_doc('Rent Escalation Rule',self.escalation_rule).frequency not in STEP_MONTHS: throw('Select an Annual or Biennial escalation rule')
        cycle_dates(self)
        self.auto_generate_invoices=1 if self.auto_generate_invoices else 0; self.next_invoice_date=None; self.total_billed=0; self.total_collected=0
        self.status='Active' if self.docstatus==1 else 'Draft'
        if self.docstatus==1:
            for r in active('Lease Agreement',property=self.property):
                if r['name']!=self.name and overlap(self.lease_start_date,self.lease_end_date,r['lease_start_date'],r['lease_end_date']): throw('Conflicting lease')
            for r in active('Property Reservation',property=self.property):
                if overlap(self.lease_start_date,self.lease_end_date,r['reservation_date'],r['expiry_date']): throw('Conflicting reservation')
            if active('Sales Agreement',property=self.property) or active('Property Allocation',property=self.property): throw('Property already committed')
    def before_cancel(self):
        lock_property(self.property)
        if active('Rent Invoice',lease=self.name) or active('Utility Bill',lease=self.name): throw('Cancel billing requests first')
        self.status='Cancelled'


def invoices(source):
    if not registry.exists('Sales Invoice'): return []
    t=get_table('Sales Invoice')
    return db.conn().execute(select(t.c.name,t.c.docstatus).where(t.c.source_doctype=='Rent Invoice',t.c.source_document==source,t.c.docstatus!=2)).all()

class RentInvoice(Document):
    def validate(self):
        if not registry.exists('Sales Invoice'): throw('ERP billing requires VeloraERP')
        if not self.lease: throw('Lease required')
        lease=get_doc('Lease Agreement',self.lease); lock_property(lease.property)
        # Reload after acquiring the property lock: concurrent cancellation must not leave stale eligibility.
        lease=get_doc('Lease Agreement',self.lease)
        if lease.docstatus!=1 or lease.landlord: throw('Only submitted own-property leases are eligible')
        if not all((lease.erp_customer,lease.erp_revenue_account,lease.ownership_evidence,lease.tax_review_reason)): throw('Lease requires approved ERP mapping and ownership evidence')
        for k in ('erp_customer','erp_revenue_account','ownership_evidence','tax_review_reason'):
            if self.get(k) and self.get(k)!=lease.get(k): throw('Billing mapping differs from submitted lease')
            setattr(self,k,lease.get(k))
        if not self.erp_customer or not self.erp_revenue_account: throw('ERP customer and revenue account required')
        customer=get_doc('Customer',self.erp_customer); account=get_doc('Account',self.erp_revenue_account)
        if customer.disabled or account.root_type!='Income' or account.is_group or account.is_control_account or account.disabled: throw('Invalid ERP mapping')
        from velora_erp.finance.source_documents import finance_settings
        if finance_settings()['base_currency']!='NGN': throw('Only NGN base currency supported')
        if self.tenant!=lease.tenant or self.property!=lease.property: throw('Lease party/property mismatch')
        if self.rent_schedule or self.due_date not in cycle_dates(lease) or not self.invoice_date or self.invoice_date!=self.due_date: throw('Invoice and due date must equal a contractual cycle start')
        from nexestate.escalation import rent_for
        due_rent=rent_for(lease,self.due_date)
        if amount(self.rent_amount)!=due_rent or amount(self.late_fee) or amount(self.waived_amount): throw(f'Only exact contractual rent supported (rent due on this date is {due_rent})')
        self.total_amount=due_rent; self.outstanding_amount=None; self.sales_invoice=None; self.status='Billing Request'
        if self.docstatus==1:
            if any(r['name']!=self.name and r['due_date']==self.due_date for r in active('Rent Invoice',lease=self.lease)): throw('Duplicate rent cycle')
    def on_submit(self):
        new_doc('Sales Invoice',party=self.erp_customer,currency='NGN',exchange_rate=1,invoice_date=self.invoice_date,posting_date=self.invoice_date,due_date=self.due_date,source_doctype=self.doctype,source_document=self.name,party_reference=self.name,lines=[dict(account=self.erp_revenue_account,description='Contractual rent '+self.name,quantity=1,rate=self.total_amount)]).insert()
    def before_cancel(self):
        lock_property(self.property)
        if invoices(self.name): throw('Cancel or delete the linked ERP invoice first')
        self.status='Cancelled'

def validate_erp_invoice(doc,source):
    get_doc('Rent Invoice',source.name)
    if doc.party!=source.erp_customer or doc.currency!='NGN' or amount(doc.exchange_rate)!=1 or doc.invoice_date!=source.invoice_date or doc.posting_date!=source.invoice_date or doc.due_date!=source.due_date or doc.party_reference!=source.name: throw('ERP invoice must preserve rent source identity and dates')
    if len(doc.lines)!=1 or amount(doc.grand_total)!=amount(source.total_amount) or amount(doc.tax_amount): throw('ERP invoice must reconcile exactly to rent source')
    line=doc.lines[0]
    if line.account!=source.erp_revenue_account or line.item_code or line.tax_code or line.tax_account or amount(line.tax_rate) or amount(line.quantity)!=1 or amount(line.rate)!=amount(source.total_amount) or amount(line.discount_percentage) or amount(line.discount_amount) or line.description!='Contractual rent '+source.name: throw('ERP rent line differs from authorised source')

def guard_source(doc):
    old=getattr(doc,'_old',None) or {}
    if old.get('source_doctype') in ('Rent Invoice','Sales Agreement','Utility Bill','Service Charge Invoice','Installment Schedule') and (doc.source_doctype!=old['source_doctype'] or doc.source_document!=old['source_document']): throw('Cannot detach estate billing source')
