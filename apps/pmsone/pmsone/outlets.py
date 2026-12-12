"""Restaurant order contribution analysis; no new accounting or stock movements."""
from decimal import Decimal, ROUND_HALF_UP
from velora import db, get_doc, registry
from velora.exceptions import PermissionDenied, DoesNotExistError
from velora.reporting.model import Column, Row, ReportResult
from pmsone.hospitality import visible_records
from pmsone.operations import nights, rows


def food_cost_analysis(filters):
    property_name=filters['property']; get_doc('Hospitality Property',property_name)
    days=set(nights(filters['from_date'],filters['to_date']))
    columns=[Column('order','Restaurant Order'),Column('date','Order Date','Date'),Column('mode','Customer Mode'),Column('net','Original Order Net','Currency'),Column('currency','Currency'),Column('cost','Verified Ingredient Cost','Currency'),Column('contribution','Order Less Ingredient Cost','Currency'),Column('food_cost_pct','Food Cost %','Float'),Column('state','Evidence Status')]
    result=[]
    with db.transaction():
        currency=get_doc('Hospitality Property',property_name).currency
        for order in visible_records('Restaurant Order',property_name):
            if order.docstatus!=1 or order.order_date not in days:continue
            net=order.net_amount;cost=contribution=pct=None;state='No reconciled ingredient issue'
            evidence=rows('PMS Kitchen Consumption',restaurant_order=order.name,docstatus=1)
            try:
                if not registry.exists('Stock Entry'):state='ERP unavailable'
                elif len(evidence)>1:state='Review duplicate cost evidence'
                elif evidence:
                    proof=get_doc('PMS Kitchen Consumption',evidence[0]['name'])
                    issue=get_doc('Stock Entry',proof.erp_stock_entry)
                    from velora_erp.finance.multicurrency import base_currency
                    if currency!=base_currency():state='Currency review required'
                    elif proof.property!=property_name or issue.docstatus!=1 or not issue.inventory_posting_batch or issue.total_value!=proof.actual_cost or issue.stock_entry_type!='Material Issue' or issue.posting_date!=order.order_date or proof.actual_cost<=0:state='Review ERP issue'
                    else:
                        cost=proof.actual_cost;state='Verified ingredient cost'
                        # A corrected resident order must not be represented as an uncorrected margin.
                        sources=rows('PMS Folio Charge',source_type='Restaurant Order',source_reference=order.name)
                        corrected=any(rows('PMS Charge Correction',charge_reference=c['name'],docstatus=1) for c in sources)
                        if corrected:state='Corrected order — contribution withheld'
                        elif net>0:
                            contribution=net-cost;pct=(cost/net*100).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)
                        else:state='Zero order amount — percentage unavailable'
            except (PermissionDenied,DoesNotExistError):state='Restricted or missing ERP evidence';cost=contribution=pct=None
            result.append(Row(values=dict(order=order.name,date=order.order_date,mode=order.customer_mode,net=net,currency=currency,cost=cost,contribution=contribution,food_cost_pct=pct,state=state),links={'order':{'doctype':'Restaurant Order','name':order.name}}))
    return ReportResult('PMS Restaurant Food Cost Analysis',columns,result,notes=['Order net is the original operational amount, not GL revenue or settled cash. Contribution is original order less verified ingredient cost, not full profit. Missing, restricted or invalid costs are never treated as zero. Excludes labour, overhead, waste, tax and subsequent financial adjustments. To date is exclusive.'])
