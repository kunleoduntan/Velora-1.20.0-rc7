"""Bounded closure increments: native ERP drafts, controlled evidence and reports."""
from decimal import Decimal, ROUND_HALF_UP
from datetime import date
import json
from velora import db, get_doc, get_list, new_doc, registry, throw
from velora.exceptions import PermissionDenied, DoesNotExistError
from velora.reporting.model import Column, Row, ReportResult
from pmsone.operations import lock, rows, internal
from pmsone.hospitality import Permanent, confirmed, enforce_business_date, amount2, visible_records, business_date
from pmsone.completion import one_record, text_required, cash_review_status
from pmsone.enterprise import order_signature, qty

class PMSSplitBilling(Permanent):
    """Two distinct payers; exact whole-charge allocation, including qualified exclusive output tax."""
    def validate(self):
        lock(self.property); b=confirmed(self.property,self.reservation)
        if not registry.exists('Sales Invoice'):throw('VeloraERP is required.')
        c=get_doc('PMS Folio Charge',self.charge_reference,ignore_permissions=True)
        if c.property!=self.property or c.reservation!=b.name or c.amount<=0:throw('Select a positive charge belonging to this reservation.')
        for dt in ('PMS Billing Request','PMS Corporate Billing Instruction','PMS Charge Correction'):
            if rows(dt,charge_reference=c.name):throw('Charge already assigned or corrected.')
        if any(x['name']!=self.name for x in rows(self.doctype,charge_reference=c.name)):throw('Charge already split.')
        if self.invoice_date!=c.charge_date or self.invoice_date>date.today() or self.due_date<self.invoice_date:throw('Invoice dates must match the source charge.')
        guest=get_doc('Guest Profile',b.guest).erp_customer_reference
        if not guest or guest==self.corporate_customer:throw('Select two distinct ERP customers.')
        g=get_doc('Customer',guest); corp=get_doc('Customer',self.corporate_customer)
        if g.disabled or corp.disabled or corp.customer_type!='Company':throw('Use active customers and an authorised corporate payer.')
        for v in (self.authorization_reference,self.authorization_evidence,self.tax_review_reason):text_required(v)
        account=get_doc('Account',self.erp_revenue_account)
        if account.root_type!='Income' or account.is_group or account.disabled:throw('Select an active posting revenue account.')
        from velora_erp.finance.multicurrency import base_currency
        if c.currency!=base_currency():throw('Split billing supports base currency only.')
        self.total_amount=amount2(c.amount); self.guest_amount=amount2(self.guest_amount)
        if not 0<self.guest_amount<self.total_amount:throw('Each payer must have a positive share.')
        self.corporate_amount=self.total_amount-self.guest_amount;self.erp_guest_customer=guest;self.currency=c.currency
        # Missing treatment on historical Alpha 5 records means reviewed no tax.
        self.tax_treatment=self.tax_treatment or 'Reviewed No Tax'
        self.tax_account=None;self.tax_rate=0;self.guest_tax=Decimal(0);self.corporate_tax=Decimal(0)
        if self.tax_treatment=='Reviewed No Tax':
            if self.tax_code:throw('Reviewed no-tax split cannot name a tax rule.')
        elif self.tax_treatment=='ERP Tax Rule':
            from velora_erp.tax.service import rules_by_code
            self.tax_code=(self.tax_code or '').strip().upper()
            matches=rules_by_code(self.invoice_date).get(self.tax_code,[])
            if len(matches)!=1:throw('Select a unique approved ERP tax rule in force on the charge date.')
            rule=matches[0]
            if rule.method!='percentage' or rule.inclusive or rule.precision!=2 or rule.tax_type not in ('VAT','Excise','Levy','Other'):throw('Only exclusive percentage output tax with two-decimal precision is supported.')
            candidates=[r for r in rows('Tax Rule',rule_code=self.tax_code,docstatus=1,approval_status='Approved') if r['effective_from']<=self.invoice_date and (not r['effective_to'] or r['effective_to']>=self.invoice_date)]
            if len(candidates)!=1 or not candidates[0]['tax_account']:throw('The approved rule needs one mapped output tax account.')
            a=get_doc('Account',candidates[0]['tax_account'])
            if a.root_type!='Liability' or a.disabled or a.is_group:throw('Tax account must be an active posting liability.')
            self.tax_account=a.name;self.tax_rate=float(rule.rate)
            def tax_for(amount):return (amount*rule.rate/100).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)
            self.guest_tax=tax_for(self.guest_amount);self.corporate_tax=tax_for(self.corporate_amount)
            if self.guest_tax+self.corporate_tax!=tax_for(self.total_amount):throw('Split tax rounding does not reconcile to the whole charge; change the allocation with payer authorization.')
        else:throw('Choose an explicit tax treatment.')
        self.flags.trusted_fields={'total_amount','corporate_amount','erp_guest_customer','currency','tax_account','tax_rate','guest_tax','corporate_tax'}
    def on_submit(self):
        c=get_doc('PMS Folio Charge',self.charge_reference,ignore_permissions=True)
        for payer,amount,tax in ((self.erp_guest_customer,self.guest_amount,self.guest_tax),(self.corporate_customer,self.corporate_amount,self.corporate_tax)):
            new_doc('Sales Invoice',party=payer,currency=self.currency,exchange_rate=1,invoice_date=self.invoice_date,posting_date=self.invoice_date,due_date=self.due_date,source_doctype=self.doctype,source_document=self.name,party_reference=c.name,narration=c.description,lines=[dict(account=self.erp_revenue_account,description=c.description,amount=amount,quantity=1,rate=amount,tax_code=self.tax_code,tax_account=self.tax_account,tax_rate=self.tax_rate,tax_amount=tax)]).insert()

def validate_split_invoice(doc,source):
    s=get_doc('PMS Split Billing',source.name);get_doc('Hospitality Property',s.property)
    c=get_doc('PMS Folio Charge',s.charge_reference,ignore_permissions=True)
    shares={s.erp_guest_customer:(s.guest_amount,s.guest_tax or Decimal(0)),s.corporate_customer:(s.corporate_amount,s.corporate_tax or Decimal(0))};amount,tax=shares.get(doc.party,(None,None))
    if amount is None or doc.currency!=s.currency or Decimal(doc.exchange_rate)!=1 or doc.invoice_date!=s.invoice_date or doc.posting_date!=s.invoice_date or doc.due_date!=s.due_date or doc.party_reference!=c.name or len(doc.lines)!=1 or doc.net_amount!=amount or doc.grand_total!=amount+tax or doc.tax_amount!=tax:throw('Invoice must match the reviewed PMS split share and dates.')
    line=doc.lines[0]
    if line.account!=s.erp_revenue_account or line.item_code or line.description!=c.description or Decimal(str(line.quantity or 0))!=1 or Decimal(str(line.rate or 0))!=amount or line.discount_percentage or line.discount_amount or (line.tax_code or None)!=(s.tax_code or None) or (line.tax_account or None)!=(s.tax_account or None) or Decimal(str(line.tax_rate or 0))!=Decimal(str(s.tax_rate or 0)) or (line.tax_amount or 0)!=tax:throw('Invoice must preserve the split price, revenue account and reviewed tax treatment.')

class PMSTillOpening(Permanent):
    def validate(self):
        lock(self.property);enforce_business_date(self.property,self.business_date);amount2(self.opening_float)
        for v in (self.cashier_reference,self.till_reference,self.opening_evidence):text_required(v)
        for x in rows(self.doctype,property=self.property,docstatus=1):
            if x['name']!=self.name and x['till_reference'].strip().casefold()==self.till_reference.strip().casefold() and (x['business_date']==self.business_date or not rows('PMS Till Closing',opening=x['name'],docstatus=1)):throw('Till already opened today or has a previous unclosed opening.')

class PMSTillClosing(Permanent):
    def validate(self):
        lock(self.property);o=one_record('PMS Till Opening',self.opening,self.property)
        enforce_business_date(self.property,o.business_date);text_required(self.closing_evidence);amount2(self.closing_cash)
        if any(x['name']!=self.name for x in rows(self.doctype,opening=o.name)):throw('Opening already used.')
        expected=Decimal(0)
        if self.no_receipts_declared:
            if self.receipt_review:throw('Do not select a receipt review for a no-receipts declaration.')
            if any(x['till_reference'].strip().casefold()==o.till_reference.strip().casefold() for x in rows('PMS Cash Session Review',property=self.property,business_date=o.business_date,docstatus=1)):throw('Till has a submitted receipt review; reconcile it.')
        else:
            if not self.receipt_review:throw('Select a receipt review or explicitly declare no receipts.')
            r=one_record('PMS Cash Session Review',self.receipt_review,self.property)
            if o.business_date!=r.business_date or o.cashier_reference.strip()!=r.cashier_reference.strip() or o.till_reference.strip()!=r.till_reference.strip():throw('Opening and receipt review must match the same till, cashier and date.')
            if r.counted_total!=self.closing_cash-o.opening_float:throw('Closing count less opening float must equal the receipt review physical count.')
            if any(x['name']!=self.name for x in rows(self.doctype,receipt_review=r.name)):throw('Receipt review already used.')
            from pmsone.enterprise import checked_cash_receipt
            for line in r.checks:
                check=one_record('PMS Cash Receipt Check',line.receipt_check,self.property)
                rec=checked_cash_receipt(check)
                if rec.payment_method!='Cash' or rec.receipt_date!=o.business_date or rec.total_amount!=check.receipt_amount:throw('Original receipt no longer reconciles.')
            expected=amount2(r.erp_receipt_total)
        self.expected_cash=amount2(o.opening_float)+expected;self.variance=self.closing_cash-self.expected_cash;self.flags.trusted_fields={'expected_cash','variance'}

class PMSKitchenIssueRequest(Permanent):
    def validate(self):
        lock(self.property)
        if not registry.exists('Stock Entry'):throw('VeloraERP is required.')
        order=one_record('Restaurant Order',self.restaurant_order,self.property);enforce_business_date(self.property,order.order_date)
        mapping=get_doc('PMS Property Warehouse',self.warehouse_mapping)
        if mapping.property!=self.property or mapping.warehouse_purpose!='Kitchen':throw('Select a mapped kitchen warehouse.')
        if rows('PMS Kitchen Consumption',restaurant_order=order.name):throw('Order already reconciled.')
        if any(x['name']!=self.name for x in rows(self.doctype,restaurant_order=order.name)):throw('Order already has an issue request.')
        tickets=rows('PMS Kitchen Ticket',restaurant_order=order.name,docstatus=1)
        if len(tickets)!=1 or tickets[0]['order_signature']!=order_signature(order):throw('A matching kitchen ticket is required.')
        get_doc('PMS Kitchen Ticket',tickets[0]['name']);a=get_doc('Account',self.expense_account)
        if a.root_type!='Expense' or a.disabled or a.is_group:throw('Select an active posting expense account.')
        expected={};versions=[]
        for line in order.items:
            recipes=[x for x in rows('PMS Menu Recipe',property=self.property,service_rate=line.service_rate,docstatus=1) if x['effective_from']<=order.order_date]
            if not recipes:throw('Every menu line needs an effective recipe.')
            recipe=get_doc('PMS Menu Recipe',max(recipes,key=lambda x:x['effective_from'])['name']);versions.append(recipe.name)
            for ing in recipe.ingredients:
                item=get_doc('Inventory Item',ing.erp_item)
                if item.stock_uom!=ing.stock_uom or item.disabled or not item.is_stock_item:throw('Ingredient master changed; review recipe.')
                expected[item.name]=expected.get(item.name,Decimal(0))+qty(ing.quantity_per_serving)*int(line.quantity)
        self.issue_reference=None
        self.recipe_snapshot=json.dumps({'recipes':sorted(versions),'stock_quantities':{k:str(v) for k,v in sorted(expected.items())}},sort_keys=True);self.flags.trusted_fields={'recipe_snapshot','issue_reference'}
    def on_submit(self):
        # Draft only. ERP owns issue approval, stock availability, valuation and posting.
        order=get_doc('Restaurant Order',self.restaurant_order);mapping=get_doc('PMS Property Warehouse',self.warehouse_mapping)
        data=json.loads(self.recipe_snapshot)
        entry=new_doc('Stock Entry',stock_entry_type='Material Issue',posting_date=order.order_date,warehouse=mapping.erp_warehouse,lines=[dict(item_code=k,quantity=Decimal(v),expense_account=self.expense_account) for k,v in data['stock_quantities'].items()]).insert()
        # Persist native read-only field via the framework's transactional direct field update.
        from sqlalchemy import update
        from velora.db.tables import get_table
        t=get_table(self.doctype);db.conn().execute(update(t).where(t.c.name==self.name).values(issue_reference=entry.name));self.issue_reference=entry.name

class PMSGuestRequestResolution(Permanent):
    def validate(self):
        lock(self.property);confirmed(self.property,self.reservation);enforce_business_date(self.property,self.resolution_date)
        r=get_doc('PMS Guest Request',self.guest_request)
        if r.property!=self.property or r.reservation!=self.reservation or r.request_status=='Resolved' or self.resolution_date<r.request_date:throw('Select an unresolved matching guest request.')
        if any(x['name']!=self.name for x in rows(self.doctype,guest_request=r.name)):throw('Request already has a resolution record.')
        text_required(self.resolution_evidence)
    def on_submit(self):
        r=get_doc('PMS Guest Request',self.guest_request);r.request_status='Resolved';r.resolution=self.resolution_evidence;r.save()

def split_report(filters):
    p=filters['property'];get_doc('Hospitality Property',p);out=[]
    cols=[Column('split','Split'),Column('payer','Payer'),Column('share','Net Share','Currency'),Column('tax','Tax','Currency'),Column('gross','Gross Share','Currency'),Column('invoice','ERP Invoice'),Column('state','Invoice State'),Column('outstanding','Outstanding','Currency')]
    for s in visible_records('PMS Split Billing',p):
        if s.docstatus!=1:continue
        for payer,share,tax in ((s.erp_guest_customer,s.guest_amount,s.guest_tax or Decimal(0)),(s.corporate_customer,s.corporate_amount,s.corporate_tax or Decimal(0))):
            state='Not visible or missing';invoice=None;outstanding=None
            if registry.exists('Sales Invoice'):
                try:
                    found=get_list('Sales Invoice',filters={'source_doctype':s.doctype,'source_document':s.name,'party':payer},fields=['name','docstatus','grand_total','amount_settled','posting_batch'],limit=1000)
                    active=[x for x in found if x['docstatus']!=2]
                    if len(active)==1:
                        a=active[0];invoice=a['name'];state='Exception' if a['grand_total']!=share+tax else 'Draft' if a['docstatus']==0 else 'Submitted' if a['posting_batch'] else 'Exception'
                        if state=='Submitted':outstanding=a['grand_total']-a['amount_settled']
                    elif len(active)>1:state='Exception: duplicate'
                    elif found:state='Cancelled'
                except PermissionDenied:state='Restricted'
            out.append(Row(values=dict(split=s.name,payer=payer,share=share,tax=tax,gross=share+tax,invoice=invoice,state=state,outstanding=outstanding)))
    return ReportResult('PMS Split Billing Reconciliation',cols,out,notes=['Two-payer base-currency charges; tax must reconcile exactly. Outstanding is native ERP invoice evidence.'])

def till_report(filters):
    p=filters['property'];get_doc('Hospitality Property',p);out=[]
    cols=[Column('opening','Opening'),Column('day','Date','Date'),Column('till','Till'),Column('float','Opening Float','Currency'),Column('closing','Closing'),Column('expected','Expected Cash','Currency'),Column('variance','Variance','Currency'),Column('state','Evidence State')]
    closing={x.opening:x for x in visible_records('PMS Till Closing',p) if x.docstatus==1}
    for o in visible_records('PMS Till Opening',p):
        if o.docstatus!=1:continue
        c=closing.get(o.name);state='Open';valid=False
        if c:
            state='Original evidence present' if c.no_receipts_declared and not c.receipt_review else 'Review required'
            if c.receipt_review:
                try:state=cash_review_status(get_doc('PMS Cash Session Review',c.receipt_review))
                except PermissionDenied:state='Restricted'
                except DoesNotExistError:state='Review required'
            valid=state=='Original evidence present'
        out.append(Row(values={'opening':o.name,'day':o.business_date,'till':o.till_reference,'float':o.opening_float,'closing':c.name if c else None,'expected':c.expected_cash if valid else None,'variance':c.variance if valid else None,'state':state}))
    return ReportResult('PMS Till Reconciliation',cols,out,notes=['Selected receipts only; excludes payouts, drops and mixed tenders. Invalid receipt evidence suppresses closing totals pending review. Not evidence of completeness of all till activity.'])

def issue_report(filters):
    p=filters['property'];get_doc('Hospitality Property',p);out=[]
    cols=[Column('request','Request'),Column('order','Order'),Column('entry','ERP Issue'),Column('status','State')]
    for x in visible_records('PMS Kitchen Issue Request',p):
        if x.docstatus!=1:continue
        state='Missing or unavailable'
        try:
            if registry.exists('Stock Entry') and x.issue_reference:
                e=get_doc('Stock Entry',x.issue_reference);state={0:'Draft',1:'Submitted — verify consumption',2:'Cancelled'}.get(e.docstatus,'Exception')
        except PermissionDenied:state='Restricted'
        except DoesNotExistError:pass
        out.append(Row(values=dict(request=x.name,order=x.restaurant_order,entry=x.issue_reference,status=state)))
    return ReportResult('PMS Kitchen Issue Queue',cols,out,notes=['A submitted ERP issue still requires actual recipe and valuation reconciliation.'])

def resolution_report(filters):
    p=filters['property'];get_doc('Hospitality Property',p)
    return ReportResult('PMS Guest Resolution Register',[Column('request','Request'),Column('resolution','Resolution'),Column('day','Date','Date')],[Row(values=dict(request=x.guest_request,resolution=x.name,day=x.resolution_date)) for x in visible_records('PMS Guest Request Resolution',p) if x.docstatus==1])

def property_summary(filters):
    p=filters['property'];get_doc('Hospitality Property',p)
    room=list(visible_records('Room',p));metrics=[('Visible rooms',len(room)),('Occupied rooms',sum(bool(x.current_reservation) for x in room)),('Vacant clean/inspected rooms',sum(not x.current_reservation and x.room_status=='Available' and x.housekeeping_status in ('Clean','Inspected') for x in room)),('Out-of-service rooms',sum(x.room_status!='Available' for x in room))]
    for dt,label in [('PMS Guest Request','Unresolved guest requests'),('PMS Till Opening','Submitted till openings')]:
        try:
            vals=list(visible_records(dt,p));metrics.append((label,sum(x.request_status!='Resolved' if dt=='PMS Guest Request' else x.docstatus==1 for x in vals)))
        except PermissionDenied:pass
    return ReportResult('PMS Property Operations Summary',[Column('metric','Metric'),Column('value','Count','Int')],[Row(values=dict(metric=k,value=v)) for k,v in metrics],notes=['Counts visible records only; current physical room state, not forecast occupancy.'])

def guard_kitchen_issue(doc):
    if not doc.name or not registry.exists('PMS Kitchen Issue Request'):return
    refs=rows('PMS Kitchen Issue Request',issue_reference=doc.name,docstatus=1)
    if not refs:return
    if len(refs)!=1:throw('Conflicting kitchen issue requests.')
    r=get_doc('PMS Kitchen Issue Request',refs[0]['name']);o=get_doc('Restaurant Order',r.restaurant_order);m=get_doc('PMS Property Warehouse',r.warehouse_mapping)
    expected={k:Decimal(v) for k,v in json.loads(r.recipe_snapshot)['stock_quantities'].items()};actual={}
    if doc.stock_entry_type!='Material Issue' or doc.posting_date!=o.order_date or doc.warehouse!=m.erp_warehouse:throw('Kitchen issue must preserve the mapped warehouse and order date.')
    for line in doc.lines:
        if line.expense_account!=r.expense_account:throw('Kitchen issue expense account cannot change.')
        actual[line.item_code]=actual.get(line.item_code,Decimal(0))+qty(line.quantity)
    if actual!=expected:throw('Kitchen issue quantities must match the submitted recipe snapshot.')
