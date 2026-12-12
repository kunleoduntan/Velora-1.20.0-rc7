from datetime import timedelta
from decimal import Decimal
import pytest
from velora import new_doc,get_doc,get_list,session_as,Session
from velora.exceptions import ValidationError,PermissionDenied
from test_erp_integration import integrated_hotel
from test_front_office import D,book
from test_hospitality import current,checkin,audit,charges,submit

def test_mixed_receipt_evidence(integrated_hotel):
    from velora_erp.finance.engine import get_account_balance
    from velora.reporting.runner import run_report
    h,ar,revenue,customer=integrated_hotel;current(h);b=book(h);checkin(h,b)
    rate=new_doc('PMS Service Rate',property=h[0],service_name='Laundry',service_category='Laundry',unit_price=150).insert()
    submit('PMS Service Order',property=h[0],reservation=b.name,service_rate=rate.name,service_date=D,quantity=1)
    c=charges(b)[0]
    args=dict(property=h[0],reservation=b.name,charge_reference=c['name'],erp_revenue_account=revenue.name,invoice_date=D,due_date=D+timedelta(days=10),tax_treatment="Reviewed No Tax",tax_review_reason="Test fixture non-taxable supply")
    with session_as(Session('desk',frozenset({'PMSOne Front Desk'}))):
        with pytest.raises(PermissionDenied):new_doc('PMS Billing Request',**args).insert()
    with session_as(Session('pms-manager',frozenset({'PMSOne Manager'}))):
        with pytest.raises(PermissionDenied):submit('PMS Billing Request',**args)
    # A draft might have survived the failed submit, depending on whether creation was authorized.
    drafts=get_list('PMS Billing Request',filters={'charge_reference':c['name']},fields=['name']);
    for d in drafts:get_doc('PMS Billing Request',d['name']).delete()
    with session_as(Session('maker',frozenset({'PMSOne Manager','Accountant','Finance Manager'}))):
        request=submit('PMS Billing Request',**args)
    invs=get_list('Sales Invoice',filters={'source_doctype':request.doctype,'source_document':request.name},fields=['name','docstatus','net_amount']);assert len(invs)==1 and invs[0]['docstatus']==0 and invs[0]['net_amount']==150
    assert get_account_balance(ar.name)==0 and get_account_balance(revenue.name)==0
    inv=get_doc('Sales Invoice',invs[0]['name']);assert inv.party==customer.name
    with pytest.raises(ValidationError):new_doc('PMS Billing Request',**args).insert()
    duplicate=new_doc('Sales Invoice',party=customer.name,currency='NGN',exchange_rate=1,invoice_date=D,posting_date=D,due_date=request.due_date,source_doctype=request.doctype,source_document=request.name,party_reference=c['name'],narration=c['description'],lines=[dict(account=revenue.name,description=c['description'],amount=150,quantity=1,rate=150)])
    with pytest.raises(ValidationError,match='active invoice'):duplicate.insert()
    inv.lines[0].rate=200
    with pytest.raises(ValidationError,match='reconcile exactly'):inv.save()
    inv.reload();inv.source_doctype=None;inv.source_document=None
    with pytest.raises(ValidationError,match='detach'):inv.save()
    inv.reload();inv.lines[0].tax_rate=5
    with pytest.raises(ValidationError):inv.save()
    inv.reload();inv.submit();inv.reload()
    assert inv.docstatus==1 and inv.posting_batch
    assert get_account_balance(ar.name)==Decimal('150') and get_account_balance(revenue.name)==Decimal('-150')
    report=run_report('PMS Billing Reconciliation',{'property':h[0]});assert report.rows[0].values['state']=='Submitted'
    assert report.rows[0].values['outstanding']==150
    cash=new_doc('Account',account_code='1000',account_name='Hotel Cash',account_group='PMSASSET',account_type='BANK',is_control_account=1,control_account_type='Bank').insert()
    # Settle only through the standard ERP Receipt; no PMS settlement ledger.
    receipt=new_doc('Receipt',receipt_date=D,posting_date=D,purpose='Customer Receipt',currency='NGN',exchange_rate=1,payment_method='Cash',cash_account=cash.name,narration='Partial hotel settlement',lines=[dict(account=ar.name,entry_side='Credit',amount=60,party_type='Customer',party=customer.name,invoice_reference=inv.name,allocation_amount=60)]).insert().submit()
    report=run_report('PMS Billing Reconciliation',{'property':h[0]});assert report.rows[0].values['settled']==60 and report.rows[0].values['outstanding']==90
    assert get_account_balance(ar.name)==90 and get_account_balance(cash.name)==60
    card=submit('Receipt',receipt_date=D,posting_date=D,purpose='Customer Receipt',currency='NGN',exchange_rate=1,payment_method='Card',cash_account=cash.name,narration='Card payment',instrument_reference='CARD-QA',lines=[dict(account=ar.name,entry_side='Credit',amount=90,party_type='Customer',party=customer.name,invoice_reference=inv.name,allocation_amount=90)])
    args=dict(property=h[0],reservation=b.name,count_date=D,evidence='Terminal report',settlement_reference='QA-1',erp_receipt=card.name,confirmed_amount=88)
    with pytest.raises(ValidationError):submit('PMS Tender Check',**args,payment_method='Bank Transfer')
    check=submit('PMS Tender Check',**args,payment_method='Card');assert check.variance==-2
    with pytest.raises(ValidationError):submit('PMS Tender Check',**args,payment_method='Card')
    assert get_account_balance(ar.name)==0 and get_account_balance(cash.name)==150
    assert run_report('PMS Tender Reconciliation',{'property':h[0]}).rows[0].values['variance']==-2
    from velora.reporting.service import export_report
    assert export_report('PMS Tender Reconciliation',{'property':h[0]})[0].startswith(b'PK')
    with session_as(Session('desk',frozenset({'PMSOne Front Desk'}))):
        with pytest.raises(PermissionDenied):get_doc('PMS Tender Check',check.name)
    card.cancel();v=run_report('PMS Tender Reconciliation',{'property':h[0]}).rows[0].values
    assert 'Exception' in v['status'] and all(v[k] is None for k in ('expected','confirmed','variance'))
    assert get_doc('PMS Tender Check',check.name).variance==-2
    assert inv.reload().amount_settled==60 and get_account_balance(cash.name)==60

def test_linen_consumption(integrated_hotel):
    from velora_erp.finance.engine import get_account_balance
    from velora_erp.finance.inventory.ledger import get_stock_balance
    h,ar,revenue,customer=integrated_hotel;current(h);b=book(h);checkin(h,b)
    new_doc('Account Group',group_code='PMSEXP',group_name='Kitchen Expenses',root_type='Expense',is_group=0).insert()
    asset=new_doc('Account',account_code='1300',account_name='Kitchen Inventory',account_group='PMSASSET',account_type='INVENTORY').insert()
    cogs=new_doc('Account',account_code='5100',account_name='Kitchen Cost',account_group='PMSEXP',account_type='COST_OF_SALES').insert()
    gain=new_doc('Account',account_code='4100',account_name='Stock Receipt Gain',account_group='PMSINCOME',account_type='OTHER_INCOME').insert()
    new_doc('Account Group',group_code='PMSGRNI',group_name='Goods received liability',root_type='Liability',is_group=0).insert()
    grni=new_doc('Account',account_code='2200',account_name='GRNI',account_group='PMSGRNI',account_type='ACCRUAL').insert()
    loss=new_doc('Account',account_code='5200',account_name='Stock Loss',account_group='PMSEXP',account_type='OPERATING_EXPENSE').insert()
    ppv=new_doc('Account',account_code='5300',account_name='Price Variance',account_group='PMSEXP',account_type='OPERATING_EXPENSE').insert()
    new_doc('Inventory Settings',settings_name='Kitchen settings',default_inventory_asset_account=asset.name,goods_received_not_invoiced_account=grni.name,cost_of_goods_sold_account=cogs.name,stock_adjustment_gain_account=gain.name,stock_adjustment_loss_account=loss.name,purchase_price_variance_account=ppv.name).insert()
    ingredient=new_doc('Inventory Item',name='KITCHEN-1',item_name='Rice',stock_uom='Each',tracking_mode='None',standard_rate=10,expense_account=cogs.name).insert()
    wh=new_doc('Warehouse',warehouse_name='Hotel Kitchen').insert()
    mapping=new_doc('PMS Property Warehouse',property=h[0],erp_warehouse=wh.name,warehouse_purpose='Linen').insert()
    submit('Stock Entry',stock_entry_type='Material Receipt',posting_date=D,warehouse=wh.name,lines=[dict(item_code=ingredient.name,quantity=10,basic_rate=10)])
    submit('PMS Linen Dispatch',property=h[0],dispatch_date=D,linen_description='Reusable towels',quantity=4,custodian='Laundry',dispatch_evidence='Custody')
    assert get_stock_balance(ingredient.name,wh.name)['qty']==10 and get_account_balance(cogs.name)==0
    issue=submit('Stock Entry',stock_entry_type='Material Issue',posting_date=D,warehouse=wh.name,lines=[dict(item_code=ingredient.name,quantity=3,expense_account=cogs.name)])
    args=dict(property=h[0],consumption_date=D,warehouse_mapping=mapping.name,erp_item=ingredient.name,erp_stock_entry=issue.name,evidence='Retired linen')
    with pytest.raises(ValidationError):submit('PMS Linen Consumption',**args,quantity=4)
    rec=submit('PMS Linen Consumption',**args,quantity=3);assert rec.actual_cost==30
    with pytest.raises(ValidationError):submit('PMS Linen Consumption',**args,quantity=3)
    assert get_stock_balance(ingredient.name,wh.name)['qty']==7 and get_account_balance(asset.name)==70 and get_account_balance(cogs.name)==30
    from velora.reporting.runner import run_report
    from velora.reporting.service import export_report
    assert run_report('PMS Linen Consumption Cost',{'property':h[0]}).rows[0].values['cost']==30
    assert export_report('PMS Linen Consumption Cost',{'property':h[0]})[0].startswith(b'PK')
    issue.cancel();v=run_report('PMS Linen Consumption Cost',{'property':h[0]}).rows[0].values
    assert v['cost'] is None and v['quantity'] is None and 'Exception' in v['status']
    assert get_doc('PMS Linen Consumption',rec.name).actual_cost==30
    assert get_stock_balance(ingredient.name,wh.name)['qty']==10 and get_account_balance(cogs.name)==0
