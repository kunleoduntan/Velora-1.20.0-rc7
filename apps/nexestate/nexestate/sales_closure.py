"""Restricted outright sale contract and authorised ERP billing; no automatic recognition or stock issue."""
from velora import Document,get_doc,new_doc,throw,db
from velora.meta.registry import registry
from velora.db.tables import get_table
from sqlalchemy import select
from nexestate.transactions import amount,lock_property,active

class EstatePaymentPlan(Document):
    def validate(self):
        if not self.plan_name or self.plan_type not in ('Outright','Installment'): throw('Outright and Installment payment plans are enabled; milestone and balloon plans are not')
        if self.plan_type=='Outright':
            if amount(self.down_payment_percent)!=100 or self.number_of_installments not in (None,0): throw('Outright plan requires 100 percent payment and no instalments')
        else:
            from nexestate.instalments import STEP
            if not 0<=amount(self.down_payment_percent)<100 or not self.number_of_installments or not 1<=self.number_of_installments<=120 or self.installment_frequency not in STEP: throw('Instalment plan needs a down payment from 0 to under 100 percent, 1 to 120 instalments and a frequency')
        if not self.is_new():
            t=get_table('Sales Agreement')
            if db.conn().execute(select(t.c.name).where(t.c.payment_plan==self.name,t.c.docstatus==1)).first(): throw('Plan is referenced by a submitted sale')
    def before_delete(self): throw('Payment plan deletion is disabled')

def sale_invoices(name):
    if not registry.exists('Sales Invoice'): return []
    t=get_table('Sales Invoice')
    return db.conn().execute(select(t.c.name).where(t.c.source_doctype=='Sales Agreement',t.c.source_document==name,t.c.docstatus!=2)).all()

class SalesAgreement(Document):
    def validate(self):
        lock_property(self.property); get_doc('Property Buyer',self.buyer)
        plan=get_doc('Estate Payment Plan',self.payment_plan)
        if plan.plan_type not in ('Outright','Installment'): throw('Only outright and instalment sales supported')
        if not self.agreement_date or amount(self.sale_price)<=0 or self.offer_letter: throw('Valid direct sale agreement required')
        fields=('erp_customer','erp_revenue_account','transfer_evidence','tax_review_reason','cost_accounting_evidence')
        if any(self.get(k) for k in fields):
            if not registry.exists('Sales Invoice') or not all(self.get(k) for k in fields): throw('Complete reviewed ERP sale mapping and evidence required')
            from velora_erp.finance.source_documents import finance_settings
            if finance_settings()['base_currency']!='NGN': throw('Only NGN base currency supported')
            c=get_doc('Customer',self.erp_customer); a=get_doc('Account',self.erp_revenue_account)
            if c.disabled or a.root_type!='Income' or a.is_group or a.is_control_account or a.disabled: throw('Invalid ERP sale mapping')
        self.total_billed=None; self.total_collected=None
        self.status='Active' if self.docstatus==1 else 'Draft'
        if self.docstatus==1:
            if any(r['name']!=self.name for r in active('Sales Agreement',property=self.property)) or active('Property Allocation',property=self.property): throw('Property already committed')
            if active('Lease Agreement',property=self.property): throw('Conflicting lease')
            if any(r['expiry_date']>=self.agreement_date for r in active('Property Reservation',property=self.property)): throw('Conflicting reservation')
    def on_submit(self):
        plan=get_doc('Estate Payment Plan',self.payment_plan)
        if plan.plan_type=='Installment':
            from nexestate.instalments import create_schedule
            create_schedule(self,plan); return
        if self.erp_customer:
            new_doc('Sales Invoice',party=self.erp_customer,currency='NGN',exchange_rate=1,invoice_date=self.agreement_date,posting_date=self.agreement_date,due_date=self.agreement_date,source_doctype=self.doctype,source_document=self.name,party_reference=self.name,lines=[dict(account=self.erp_revenue_account,description='Authorised property sale '+self.name,quantity=1,rate=self.sale_price)]).insert()
    def before_cancel(self):
        lock_property(self.property)
        if sale_invoices(self.name) or active('Property Allocation',sales_agreement=self.name): throw('Cancel linked sale records first')
        from nexestate.instalments import schedule_rows,invoices_of
        rows=schedule_rows(self.name)
        if any(invoices_of(r['name']) for r in rows): throw('Cancel the instalment invoices first')
        for r in rows: get_doc('Installment Schedule',r['name'],ignore_permissions=True).cancel(ignore_permissions=True)
        self.status='Terminated'

def validate_sale_invoice(doc,source):
    get_doc('Sales Agreement',source.name)
    if not all(source.get(k) for k in ('erp_customer','erp_revenue_account','transfer_evidence','tax_review_reason','cost_accounting_evidence')): throw('Sale has no reviewed billing authority')
    if doc.party!=source.erp_customer or doc.currency!='NGN' or amount(doc.exchange_rate)!=1 or any(doc.get(k)!=source.agreement_date for k in ('invoice_date','posting_date','due_date')) or doc.party_reference!=source.name: throw('ERP sale invoice identity mismatch')
    if len(doc.lines)!=1 or amount(doc.grand_total)!=amount(source.sale_price) or amount(doc.tax_amount): throw('ERP sale amount mismatch')
    l=doc.lines[0]
    if l.account!=source.erp_revenue_account or l.item_code or l.tax_code or l.tax_account or amount(l.tax_rate) or amount(l.quantity)!=1 or amount(l.rate)!=amount(source.sale_price) or amount(l.discount_percentage) or amount(l.discount_amount) or l.description!='Authorised property sale '+source.name: throw('ERP sale line mismatch')
