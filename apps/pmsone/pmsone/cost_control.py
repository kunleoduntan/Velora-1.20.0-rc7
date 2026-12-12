"""Independent reconciliation evidence. Never posts to cash, stock or GL."""
from decimal import Decimal
from velora import get_doc,get_list,registry,throw
from velora.exceptions import PermissionDenied, DoesNotExistError
from velora.reporting.model import Column,Row,ReportResult
from pmsone.hospitality import Permanent,enforce_business_date,amount2,visible_records
from pmsone.operations import lock,rows
from pmsone.enterprise import checked_cash_receipt,qty

class PMSTenderCheck(Permanent):
    def validate(self):
        lock(self.property);enforce_business_date(self.property,self.count_date)
        rec=checked_cash_receipt(self,('Card','Bank Transfer','Mobile Money'))
        if rec.payment_method!=self.payment_method:throw('Tender method must match the posted ERP receipt.')
        if any(x['name']!=self.name for x in rows(self.doctype,erp_receipt=rec.name)):throw('Receipt already reconciled.')
        if rows('PMS Cash Receipt Check',erp_receipt=rec.name):throw('Receipt already checked as cash.')
        if not self.settlement_reference.strip() or not self.evidence.strip():throw('Independent settlement reference and evidence required.')
        if amount2(self.confirmed_amount)<0:throw('Confirmed tender cannot be negative.')
        self.receipt_amount=amount2(rec.total_amount)
        self.variance=amount2(self.confirmed_amount)-self.receipt_amount
        self.flags.trusted_fields={'receipt_amount','variance'}

class PMSLinenConsumption(Permanent):
    def validate(self):
        lock(self.property);enforce_business_date(self.property,self.consumption_date)
        if not registry.exists('Stock Entry'):throw('VeloraERP required for stock evidence.')
        mapping=get_doc('PMS Property Warehouse',self.warehouse_mapping)
        item=get_doc('Inventory Item',self.erp_item)
        entry=get_doc('Stock Entry',self.erp_stock_entry)
        if mapping.property!=self.property or mapping.warehouse_purpose!='Linen' or item.disabled or not item.is_stock_item:throw('Use an active stock item and the mapped property linen warehouse.')
        if entry.docstatus!=1 or entry.stock_entry_type!='Material Issue' or not entry.inventory_posting_batch or entry.posting_date!=self.consumption_date or entry.warehouse!=mapping.erp_warehouse:throw('Use a posted same-date ERP linen Material Issue.')
        if any(x['name']!=self.name for x in rows(self.doctype,erp_stock_entry=entry.name)) or rows('PMS Kitchen Consumption',erp_stock_entry=entry.name):throw('Stock issue already reconciled.')
        from velora_erp.finance.multicurrency import base_currency
        if base_currency()!=get_doc('Hospitality Property',self.property).currency:throw('Base-currency properties only.')
        ledger=get_list('Stock Ledger Record',filters={'voucher_type':'Stock Entry','voucher_no':entry.name},fields=['item_code','warehouse','actual_qty','stock_value_difference','posting_date'],limit=5000)
        if not ledger or len(ledger)>=5000:throw('Missing or excessive stock-ledger evidence.')
        quantity=Decimal(0);cost=Decimal(0)
        for row in ledger:
            if row['item_code']!=item.name or row['warehouse']!=entry.warehouse or row['posting_date']!=entry.posting_date or row['actual_qty']>=0 or row['stock_value_difference']>0:throw('Use an exact single-item material issue without reversing movements.')
            quantity+=qty(-row['actual_qty']);cost-=row['stock_value_difference']
        if quantity!=qty(self.quantity) or cost<=0 or cost!=entry.total_value or cost!=amount2(cost):throw('Quantity or actual cost does not reconcile to ERP issue.')
        self.actual_cost=cost;self.stock_uom=item.stock_uom
        self.flags.trusted_fields={'actual_cost','stock_uom'}

def tender_report(filters):
    prop=filters['property'];get_doc('Hospitality Property',prop)
    cols=[Column('check','Tender Check'),Column('date','Business Date','Date'),Column('method','Method'),Column('receipt','ERP Receipt'),Column('expected','Receipt Amount','Currency'),Column('confirmed','Confirmed Amount','Currency'),Column('variance','Variance','Currency'),Column('status','Current Evidence Status')];out=[]
    for x in visible_records('PMS Tender Check',prop):
        if x.docstatus!=1:continue
        state='ERP unavailable';expected=confirmed=variance=None;receipt=None
        if registry.exists('Receipt'):
            try:
                rec=get_doc('Receipt',x.erp_receipt);receipt=rec.name
                state='Posted' if rec.docstatus==1 and rec.posting_batch and rec.total_amount==x.receipt_amount and rec.payment_method==x.payment_method else 'Exception — review receipt'
                if state=='Posted':expected=x.receipt_amount;confirmed=x.confirmed_amount;variance=x.variance
            except PermissionDenied:state='Restricted'
            except DoesNotExistError:state='Exception — missing receipt' 
        out.append(Row(values=dict(check=x.name,date=x.count_date,method=x.payment_method,receipt=receipt,expected=expected,confirmed=confirmed,variance=variance,status=state)))
    return ReportResult('PMS Tender Reconciliation',cols,out,notes=['Selected receipt evidence only; not bank reconciliation or complete tender coverage. Invalid or cancelled ERP sources are shown as exceptions without active amounts. Variances never post to GL.'])

def linen_report(filters):
    prop=filters['property'];get_doc('Hospitality Property',prop)
    cols=[Column('record','Consumption Evidence'),Column('date','Date','Date'),Column('item','ERP Item'),Column('quantity','Quantity','Float'),Column('uom','Stock UOM'),Column('cost','Actual Cost','Currency'),Column('status','Current Evidence Status')];out=[]
    for x in visible_records('PMS Linen Consumption',prop):
        if x.docstatus!=1:continue
        state='ERP unavailable';cost=None
        if registry.exists('Stock Entry'):
            try:
                entry=get_doc('Stock Entry',x.erp_stock_entry)
                state='Posted' if entry.docstatus==1 and entry.inventory_posting_batch and entry.total_value==x.actual_cost else 'Exception — review stock issue'
                if state=='Posted':cost=x.actual_cost
            except PermissionDenied:state='Restricted'
            except DoesNotExistError:state='Exception — missing stock issue'
        out.append(Row(values=dict(record=x.name,date=x.consumption_date,item=x.erp_item,quantity=x.quantity if state=='Posted' else None,uom=x.stock_uom,cost=cost,status=state)))
    return ReportResult('PMS Linen Consumption Cost',cols,out,notes=['Only actual consumed or retired stock supported by native ERP issues; reusable linen dispatch and returns are not expenses.'])
