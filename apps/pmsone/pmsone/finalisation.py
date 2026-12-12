"""Bounded final-closure operations. All financial postings remain native ERP."""
from decimal import Decimal, ROUND_HALF_UP
from velora import db, get_doc, get_list, new_doc, registry, throw
from velora.exceptions import PermissionDenied, DoesNotExistError
from velora.reporting.model import Column, Row, ReportResult
from pmsone.operations import lock, rows, nights
from pmsone.hospitality import Permanent, amount2, visible_records
from pmsone.completion import one_record, text_required, booking_calendar

class PMSWalkInBilling(Permanent):
    """Invoice a completed non-resident order; no duplicate folio or GL."""
    def validate(self):
        lock(self.property)
        if not registry.exists('Sales Invoice'):throw('VeloraERP is required.')
        o=one_record('Restaurant Order',self.restaurant_order,self.property)
        if o.customer_mode!='Walk-in' or o.reservation or not o.erp_customer:throw('Select a completed walk-in restaurant order.')
        if any(x['name']!=self.name for x in rows(self.doctype,restaurant_order=o.name)):throw('Walk-in order already has a billing request.')
        if self.invoice_date!=o.order_date or self.due_date<self.invoice_date:throw('Invoice date must match the order date.')
        text_required(self.tax_review_reason)
        customer=get_doc('Customer',o.erp_customer);account=get_doc('Account',self.erp_revenue_account)
        if customer.disabled or account.disabled or account.is_group or account.root_type!='Income':throw('Select active ERP customer and posting revenue account.')
        from velora_erp.finance.multicurrency import base_currency
        self.currency=get_doc('Hospitality Property',self.property).currency
        if self.currency!=base_currency():throw('Walk-in billing supports base currency only.')
        self.erp_customer=customer.name;self.amount=amount2(o.net_amount)
        if self.amount<=0:throw('A positive source amount is required.')
        self.tax_account=None;self.tax_rate=0;self.tax_amount=Decimal(0)
        if self.tax_treatment=='Reviewed No Tax':
            if self.tax_code:throw('Reviewed no-tax billing cannot name a tax rule.')
        elif self.tax_treatment=='ERP Tax Rule':
            from velora_erp.tax.service import rules_by_code
            self.tax_code=(self.tax_code or '').strip().upper();matches=rules_by_code(self.invoice_date).get(self.tax_code,[])
            if len(matches)!=1:throw('Select a unique approved ERP tax rule in force on the charge date.')
            rule=matches[0]
            if rule.method!='percentage' or rule.inclusive or rule.precision!=2 or rule.tax_type not in ('VAT','Excise','Levy','Other'):throw('Only exclusive percentage output tax with two-decimal precision is supported.')
            candidates=[r for r in rows('Tax Rule',rule_code=self.tax_code,docstatus=1,approval_status='Approved') if r['effective_from']<=self.invoice_date and (not r['effective_to'] or r['effective_to']>=self.invoice_date)]
            if len(candidates)!=1 or not candidates[0]['tax_account']:throw('Approved rule requires a mapped tax account.')
            a=get_doc('Account',candidates[0]['tax_account'])
            if a.root_type!='Liability' or a.disabled or a.is_group:throw('Tax account must be an active posting liability.')
            self.tax_account=a.name;self.tax_rate=float(rule.rate);self.tax_amount=(self.amount*rule.rate/100).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)
        else:throw('Choose an explicit tax treatment.')
        self.flags.trusted_fields={'erp_customer','amount','currency','tax_account','tax_rate','tax_amount'}
    def on_submit(self):
        desc='Walk-in restaurant order '+self.restaurant_order
        new_doc('Sales Invoice',party=self.erp_customer,currency=self.currency,exchange_rate=1,invoice_date=self.invoice_date,posting_date=self.invoice_date,due_date=self.due_date,source_doctype=self.doctype,source_document=self.name,party_reference=self.restaurant_order,narration=desc,lines=[dict(account=self.erp_revenue_account,description=desc,amount=self.amount,quantity=1,rate=self.amount,tax_code=self.tax_code,tax_account=self.tax_account,tax_rate=self.tax_rate,tax_amount=self.tax_amount)]).insert()


def validate_walkin_invoice(doc,source):
    s=get_doc('PMS Walk-in Billing',source.name);get_doc('Hospitality Property',s.property)
    o=one_record('Restaurant Order',s.restaurant_order,s.property)
    if o.customer_mode!='Walk-in' or o.erp_customer!=s.erp_customer or o.net_amount!=s.amount:throw('Original walk-in order no longer reconciles.')
    if doc.party!=s.erp_customer or doc.currency!=s.currency or Decimal(doc.exchange_rate)!=1 or doc.invoice_date!=s.invoice_date or doc.posting_date!=s.invoice_date or doc.due_date!=s.due_date or doc.party_reference!=o.name or len(doc.lines)!=1 or doc.net_amount!=s.amount or doc.grand_total!=s.amount+s.tax_amount or doc.tax_amount!=s.tax_amount:throw('Invoice must match the reviewed walk-in billing source.')
    l=doc.lines[0]
    if l.account!=s.erp_revenue_account or l.item_code or l.description!='Walk-in restaurant order '+o.name or Decimal(str(l.quantity or 0))!=1 or Decimal(str(l.rate or 0))!=s.amount or l.discount_percentage or l.discount_amount or (l.tax_code or None)!=(s.tax_code or None) or (l.tax_account or None)!=(s.tax_account or None) or Decimal(str(l.tax_rate or 0))!=Decimal(str(s.tax_rate or 0)) or (l.tax_amount or 0)!=s.tax_amount:throw('Invoice must preserve the reviewed walk-in price, account and tax.')


def walkin_reconciliation(filters):
    p=filters['property'];get_doc('Hospitality Property',p);out=[]
    cols=[Column('order','Order'),Column('day','Date','Date'),Column('net','Net','Currency'),Column('billing','Billing Request'),Column('invoice','ERP Invoice'),Column('gross','Gross Invoice','Currency'),Column('outstanding','Outstanding','Currency'),Column('state','State')]
    for o in visible_records('Restaurant Order',p):
        if o.docstatus!=1 or o.customer_mode!='Walk-in':continue
        state='No visible billing request';bname=invoice=gross=outstanding=None;links={'order':{'doctype':'Restaurant Order','name':o.name}}
        try:
            bills=get_list('PMS Walk-in Billing',filters={'restaurant_order':o.name},fields=['name','docstatus'],limit=2)
            if len(bills)==1:
                b=get_doc('PMS Walk-in Billing',bills[0]['name']);bname=b.name;state='Draft billing request' if b.docstatus==0 else 'No visible invoice'
                if b.docstatus==1 and registry.exists('Sales Invoice'):
                    found=get_list('Sales Invoice',filters={'source_doctype':b.doctype,'source_document':b.name,'party':b.erp_customer},fields=['name','docstatus','grand_total','amount_settled','posting_batch'],limit=1000);active=[x for x in found if x['docstatus']!=2]
                    if len(active)==1:
                        a=active[0];invoice=a['name'];gross=a['grand_total'];state='Exception' if gross!=b.amount+b.tax_amount else 'Draft invoice' if a['docstatus']==0 else 'Submitted' if a['posting_batch'] else 'Exception'
                        if state=='Submitted':outstanding=gross-a['amount_settled']
                    elif len(active)>1:state='Exception: duplicate'
                    elif found:state='Cancelled invoice'
        except PermissionDenied:state='Restricted'
        out.append(Row(values=dict(order=o.name,day=o.order_date,net=o.net_amount,billing=bname,invoice=invoice,gross=gross,outstanding=outstanding,state=state),links=links))
    return ReportResult('PMS Walk-in Billing Reconciliation',cols,out,notes=['Walk-in completed orders only; no folio charges or stock movement generated by billing. Native receipt settlement only.'])


def calendar_matrix(filters):
    # Pivot the existing permission-aware allocation report; no new availability semantics.
    detail=booking_calendar(filters);days=nights(filters['from_date'],filters['to_date']);cols=[Column('room','Room')]+[Column('d'+d.strftime('%Y%m%d'),d.isoformat(),width=155) for d in days];group={}
    for row in detail.rows:
        v=row.values;room=row.links['room']['name'];out=group.setdefault(room,Row(values={'room':v['room']},links={'room':row.links['room']}));key='d'+v['day'].strftime('%Y%m%d')
        out.values[key]=v['reservation'] or v['state']
        if v['reservation']:out.links[key]={'doctype':'Reservation','name':v['reservation']}
    return ReportResult('PMS Booking Calendar Matrix',cols,sorted(group.values(),key=lambda r:str(r.values['room'])),notes=detail.notes+['Native date-column report with reservation drill-down. Not a drag-and-drop console.'])


def kitchen_queue(filters):
    from pmsone.enterprise import order_signature
    p=filters['property'];get_doc('Hospitality Property',p);out=[]
    cols=[Column('order','Order'),Column('day','Date','Date'),Column('mode','Mode'),Column('menu','Menu Rate'),Column('qty','Quantity','Int'),Column('ticket','Kitchen Ticket'),Column('state','Preparation State')]
    for o in visible_records('Restaurant Order',p):
        if o.order_date!=filters['business_date'] or o.docstatus==2:continue
        ticket=None;state='Awaiting kitchen' if o.docstatus==0 else 'Completed without kitchen ticket'
        try:
            ts=get_list('PMS Kitchen Ticket',filters={'restaurant_order':o.name},fields=['name','docstatus','order_signature'],limit=2)
            if len(ts)==1:
                t=ts[0];ticket=t['name'];state='Preparation draft' if t['docstatus']==0 else 'Prepared' if t['docstatus']==1 and t['order_signature']==order_signature(o) else 'Review required'
        except PermissionDenied:state='Restricted'
        for line in o.items:
            out.append(Row(values=dict(order=o.name,day=o.order_date,mode=o.service_mode,menu=line.service_rate,qty=line.quantity,ticket=ticket,state=state),links={'order':{'doctype':'Restaurant Order','name':o.name}}))
    return ReportResult('PMS Kitchen Preparation Queue',cols,out,notes=['Native operational queue, not a real-time kitchen display. Submitted orders without preparation evidence require review.'])
