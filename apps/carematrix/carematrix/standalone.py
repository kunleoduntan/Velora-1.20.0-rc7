"""Source-backed operational billing records; no GL or synthetic cash movements.
All events are created inside the source transaction. Backend switching requires reconciliation.
"""
from contextvars import ContextVar
from decimal import Decimal, ROUND_HALF_UP
import hashlib, json
from velora import Document, db
from . import host

EVENT = 'CareMatrix Financial Event'
TOKEN = ContextVar('cm_event', default=False)

def money(value):
    d = Decimal(str(value or 0))
    if not d.is_finite(): host.throw('Invalid monetary amount')
    return d.quantize(Decimal('.01'), rounding=ROUND_HALF_UP)

def erp_available():
    return all(host.registry.exists(t) for t in ('Customer','Sales Invoice','Receipt','Payment','Inventory Item','Batch','Delivery Note','Stock Entry'))

def integrated():
    available = erp_available()
    local = any(host.registry.exists(t) and host.db.count(t,{'docstatus':['in',[1,2]]}) for t in (EVENT,'CareMatrix Stock Batch','CareMatrix Stock Issue','CareMatrix Stock Movement'))
    # Inspect all recorded source references, including cancelled history. Never switch books implicitly.
    refs={'Patient Invoice':('sales_invoice','insurer_sales_invoice'),'Patient Payment':('payment_entry',),'HMO Capitation Run':('sales_invoice',),'Insurance Claim':('insurer_sales_invoice','payment_entry'),'Pharmacy Dispensing':('delivery_note','stock_entry'),'Patient Immunization Record':('delivery_note','stock_entry')}
    historical_erp=False
    for dt,fields in refs.items():
        if not host.registry.exists(dt):continue
        for f in fields:
            for ref in host.get_all(dt,filters={f:['is','set']},pluck=f):
                if ref and not str(ref).startswith(('CMF-','CMS-')): historical_erp=True;break
            if historical_erp:break
        if historical_erp:break
    if historical_erp and (local or not available):host.throw('Existing ERP and/or standalone accounting or stock references require reconciliation before changing backend.')
    if local:return False
    if available and not host.registry.get("Payment").get_field("refund_receipt"):
        host.throw("Upgrade VeloraERP to a compatible receipt-refund release before using integrated CareMatrix.")
    return available

def currency(value=None):
    base = host.settings_value('default_currency')
    if not base: host.throw('Set the base currency in CareMatrix Settings.')
    if value and value != base: host.throw('Cross-currency CareMatrix transactions require a qualified exchange-rate integration.')
    if integrated():
        from velora_erp.finance.multicurrency import base_currency
        if base_currency() != base: host.throw('CareMatrix currency must match the ERP base currency until foreign currency integration is qualified.')
    return base

def party_lock(party):
    # Serialize party events using the native settings row. Coarse by design until PostgreSQL qualification.
    host.db.get_value('CareMatrix Settings','CareMatrix Settings','name',for_update=True)

def key(*parts):
    return 'CMF-'+hashlib.sha256(json.dumps(parts,default=str,separators=(',',':')).encode()).hexdigest()[:32]

def get(name):
    return host.get_doc(EVENT,name) if name and host.db.exists(EVENT,name) else None

def sum_events(party, types, invoice=None):
    filt={'party':party,'event_type':['in',types],'docstatus':1}
    if invoice is not None: filt['invoice_reference']=invoice
    return sum((money(v) for v in host.get_all(EVENT,filters=filt,pluck='amount')),Decimal(0))

def outstanding(invoice):
    doc=get(invoice)
    if not doc or doc.docstatus!=1 or doc.event_type!='Invoice': return 0.0
    return float(money(doc.amount)-sum_events(doc.party,['Receipt','Allocation'],invoice))

def balance(party):
    return sum_events(party,['Deposit'])-sum_events(party,['Refund','Allocation'])

class FinancialEvent(Document):
    def validate(self):
        if not TOKEN.get(): host.throw('Financial events are generated from authorised source documents only.')
        if money(self.amount)<=0: host.throw('Financial event amount must be positive.')
    def before_submit(self):
        if not TOKEN.get(): host.throw('Submit the source document, not its financial event.')
    def before_cancel(self):
        if not TOKEN.get(): host.throw('Cancel the source document, not its financial event.')
    def before_delete(self):
        host.throw('Financial event history cannot be deleted.')

def create(kind,party,amount,*,on,cur=None,source=None,reference=None,invoice=None,cash=0,tax=0,method=None,details=None,discriminator=None):
    cur=currency(cur); amount=money(amount); cash=money(cash); tax=money(tax)
    if not source or len(source)!=2 or not all(source): host.throw('A source document is required for a CareMatrix financial event.')
    if not host.registry.exists(source[0]) or not host.db.exists(source[0],source[1]): host.throw('Financial source does not exist.')
    name=key(kind,source,party,invoice,discriminator)
    values=dict(event_type=kind,party=party,currency=cur,posting_date=host.getdate(on),amount=amount,cash_amount=cash,tax_amount=tax,invoice_reference=invoice,source_doctype=source[0],source_document=source[1],external_reference=reference,method=method,details=json.dumps(details,default=str) if details is not None else None)
    with db.transaction():
        party_lock(party)
        old=get(name)
        if old:
            if old.docstatus!=1 or any(str(old.get(k) or '')!=str(v or '') for k,v in values.items() if k not in ('amount','cash_amount','tax_amount')) or any(money(old.get(k))!=v for k,v in [('amount',amount),('cash_amount',cash),('tax_amount',tax)]): host.throw('Financial event already exists with different data or is cancelled.')
            return name,True
        if amount<=0: host.throw('Financial event amount must be positive.')
        if invoice:
            target=get(invoice)
            if not target or target.docstatus!=1 or target.party!=party or target.currency!=cur or target.event_type!='Invoice': host.throw('Invalid invoice allocation.')
            if amount>money(outstanding(invoice)): host.throw('Allocation exceeds invoice outstanding.')
        if kind in ('Refund','Allocation') and amount>balance(party): host.throw('Insufficient available deposit.')
        token=TOKEN.set(True)
        try:
            doc=host.get_doc({'doctype':EVENT,'name':name,**values});doc.insert(ignore_permissions=True);doc.submit(ignore_permissions=True)
        finally: TOKEN.reset(token)
    return name,True

def cancel(name):
    with db.transaction():
        doc=get(name)
        if not doc: host.throw('Financial event not found.')
        party_lock(doc.party)
        if doc.docstatus==2:return
        if doc.event_type=='Invoice' and sum_events(doc.party,['Receipt'],name)>0: host.throw('Cancel allocated receipts before cancelling this invoice.')
        if doc.event_type=='Deposit' and balance(doc.party)<money(doc.amount):host.throw('Deposit has been used or refunded; reverse the linked events first.')
        token=TOKEN.set(True)
        try:
            if doc.event_type=='Invoice':
                for ref in host.get_all(EVENT,filters={'invoice_reference':name,'event_type':'Allocation','docstatus':1},pluck='name'):cancel(ref)
            doc.cancel(ignore_permissions=True)
        finally:TOKEN.reset(token)
