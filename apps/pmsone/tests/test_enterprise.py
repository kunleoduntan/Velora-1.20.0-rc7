from datetime import timedelta
from decimal import Decimal
import pytest
from velora import new_doc,get_doc,db,Session,session_as
from velora.exceptions import ValidationError,PermissionDenied
from velora.reporting.runner import run_report
from velora.reporting.service import export_report
from test_front_office import hotel,book,slots,D,END,event
from test_hospitality import current,checkin,audit,charges,submit,Y
from test_erp_integration import integrated_hotel
from pmsone.operations import rows


def test_group_confirmation_atomic(hotel):
    h=hotel;a=book(h,submit=False);b=book(h,(0,1),submit=False)
    group=new_doc('PMS Group Reservation',property=h[0],group_name='Conference',contact_name='Coordinator',members=[dict(reservation=a.name),dict(reservation=b.name)]).insert()
    with pytest.raises(ValidationError):group.submit()
    assert not slots(reservation=a.name) and not slots(reservation=b.name)
    assert get_doc('Reservation',a.name).docstatus==0 and get_doc('Reservation',b.name).docstatus==0
    group.delete();b.delete();b=book(h,(1,),submit=False)
    group=submit('PMS Group Reservation',property=h[0],group_name='Conference',contact_name='Coordinator',members=[dict(reservation=a.name),dict(reservation=b.name)])
    assert group.total_amount==500 and get_doc('Reservation',a.name).docstatus==1 and get_doc('Reservation',b.name).docstatus==1
    with pytest.raises(ValidationError):group.cancel()


def test_extension_move_checkout(hotel):
    h=hotel;current(h,Y);b=book(h,start=Y,end=D);checkin(h,b,Y)
    ext=submit('PMS Stay Extension',property=h[0],reservation=b.name,room=h[1][0],action_date=Y,new_departure_date=END,rate_plan=h[3],reason='Guest request')
    assert ext.previous_departure_date==D and ext.additional_amount==250 and get_doc('Reservation',b.name).departure_date==D
    assert len(slots(reservation=b.name))==3
    assert audit(h,Y).charge_total==100
    event(h,'Room Move',b,from_room=h[1][0],to_room=h[1][1],reason='Quiet room')
    assert len(slots(reservation=b.name,room=h[1][1]))==2
    assert run_report('PMS Stay Extension Register',{'property':h[0]}).rows[0].values['amount']==250
    event(h,'Check Out',b,room=h[1][1],operational_checkout_note='Guest departed')
    assert len(slots(reservation=b.name))==1


def test_extension_conflict(hotel):
    h=hotel;current(h);b=book(h);checkin(h,b);book(h,start=END,end=END+timedelta(days=1))
    with pytest.raises(ValidationError,match='conflicts'):submit('PMS Stay Extension',property=h[0],reservation=b.name,room=h[1][0],action_date=D,new_departure_date=END+timedelta(days=2),rate_plan=h[3],reason='More time')
    assert len(slots(reservation=b.name))==2


def test_prebilling_reversal(hotel):
    h=hotel;current(h);b=book(h);checkin(h,b)
    rate=new_doc('PMS Service Rate',property=h[0],service_name='Laundry',service_category='Laundry',unit_price=25).insert()
    submit('PMS Service Order',property=h[0],reservation=b.name,service_rate=rate.name,service_date=D,quantity=2)
    c=charges(b)[0];kw=dict(property=h[0],reservation=b.name,charge_reference=c['name'],correction_date=D,reason='Duplicate charge confirmed')
    with session_as(Session('desk',frozenset({'PMSOne Front Desk'}))):
        with pytest.raises(PermissionDenied):submit('PMS Charge Correction',**kw)
    with session_as(Session('manager',frozenset({'PMSOne Manager'}))):
        reversal=submit('PMS Charge Correction',**kw)
    assert reversal.reversal_amount==-50 and sorted(x['amount'] for x in charges(b))==[-50,50]
    assert run_report('PMS Folio Register',{'property':h[0]}).rows[0].values['charges']==0
    with pytest.raises(ValidationError):submit('PMS Charge Correction',**kw)
    assert audit(h).charge_total==150
    with pytest.raises(ValidationError):submit('PMS Charge Correction',**{**kw,'charge_reference':next(c['name'] for c in charges(b) if c['source_type']=='Night Audit')})


def test_kitchen_ticket_binding(hotel):
    h=hotel;current(h);b=book(h);checkin(h,b)
    rate=new_doc('PMS Service Rate',property=h[0],service_name='Meal',service_category='Food and Beverage',unit_price=20).insert()
    order=new_doc('Restaurant Order',property=h[0],reservation=b.name,order_date=D,guest_count=1,service_mode='Room Service',service_confirmation='Delivered',items=[dict(service_rate=rate.name,quantity=2)]).insert()
    ticket=submit('PMS Kitchen Ticket',property=h[0],restaurant_order=order.name,prepared_date=D,kitchen_station='Hot kitchen',prepared_by='Chef',preparation_notes='Prepared')
    assert len(ticket.order_signature)==64 and not charges(b)
    order.items[0].quantity=3;order.save()
    with pytest.raises(ValidationError,match='match the prepared'):order.submit()
    order.reload();order.items[0].quantity=2;order.save();order.submit()
    assert charges(b)[0]['amount']==40


def test_maintenance_and_forecast(hotel):
    h=hotel;current(h);b=book(h)
    m=submit('PMS Room Maintenance',property=h[0],room=h[1][1],from_date=D,to_date=END,issue_description='AC repair',assigned_to='Engineer')
    assert get_doc('PMS Room Maintenance',m.name).room_block and get_doc('Room Block',m.room_block).docstatus==1
    with pytest.raises(ValidationError):book(h,(1,))
    result=run_report('PMS Booking Forecast',{'property':h[0],'from_date':D,'to_date':END})
    first=result.rows[0].values;assert first['sellable']==2 and first['booked']==1 and first['available']==1 and first['occupancy']==50 and first['known']==150
    content,_=export_report('PMS Booking Forecast',{'property':h[0],'from_date':D,'to_date':END});assert content.startswith(b'PK')
    with pytest.raises(ValidationError):submit('PMS Room Maintenance',property=h[0],room=h[1][0],from_date=D,to_date=END,issue_description='Repair',assigned_to='Engineer')


def test_appointment_conflicts_and_mapping(hotel):
    h=hotel;current(h);b=book(h)
    resource=new_doc('PMS Service Resource',property=h[0],resource_name='Spa 1',category='Spa').insert()
    rate=new_doc('PMS Service Rate',property=h[0],service_name='Massage',service_category='Spa',unit_price=30).insert()
    kw=dict(property=h[0],reservation=b.name,resource=resource.name,service_rate=rate.name,appointment_date=D,start_minute=600,end_minute=660)
    a=submit('PMS Service Appointment',**kw)
    with pytest.raises(ValidationError,match='already booked'):submit('PMS Service Appointment',**{**kw,'start_minute':630,'end_minute':690})
    with pytest.raises(ValidationError):b.cancel()
    a.cancel();submit('PMS Service Appointment',**kw)
    room_type=get_doc('Room',h[1][0]).room_type
    kw=dict(property=h[0],channel_name='QA channel',external_room_type='DLX',external_rate_code='BAR',room_type=room_type,rate_plan=h[3])
    new_doc('PMS Channel Mapping',**kw).insert()
    with pytest.raises(ValidationError,match='Duplicate'):new_doc('PMS Channel Mapping',**kw).insert()


def test_erp_deposit_and_cash_receipt(integrated_hotel):
    from velora_erp.finance.engine import get_account_balance
    from velora import get_list
    h,ar,revenue,customer=integrated_hotel;current(h);b=book(h);checkin(h,b)
    new_doc('Account Group',group_code='PMSLIAB',group_name='Guest Deposits',root_type='Liability',is_group=0).insert()
    adv=new_doc('Account',account_code='2100',account_name='Guest Advance',account_group='PMSLIAB',account_type='CUSTOMER_ADVANCE',requires_party=1).insert()
    customer.advance_account=adv.name;customer.save()
    cash=new_doc('Account',account_code='1000',account_name='Hotel Cash',account_group='PMSASSET',account_type='BANK',is_control_account=1,control_account_type='Bank').insert()
    rec=submit('Receipt',receipt_date=D,posting_date=D,purpose='Customer Advance',currency='NGN',exchange_rate=1,payment_method='Cash',cash_account=cash.name,narration='Guest advance',lines=[dict(account=adv.name,entry_side='Credit',amount=80,party_type='Customer',party=customer.name)])
    deposit=submit('PMS Guest Deposit',property=h[0],reservation=b.name,erp_receipt=rec.name,evidence='Original receipt')
    assert deposit.deposit_amount==80 and get_account_balance(adv.name)==-80 and get_account_balance(cash.name)==80
    assert run_report('PMS Deposit Evidence',{'property':h[0]}).rows[0].values['state']=='Posted'
    with pytest.raises(ValidationError):submit('PMS Guest Deposit',property=h[0],reservation=b.name,erp_receipt=rec.name,evidence='Duplicate')
    rate=new_doc('PMS Service Rate',property=h[0],service_name='Laundry',service_category='Laundry',unit_price=25).insert()
    submit('PMS Service Order',property=h[0],reservation=b.name,service_rate=rate.name,service_date=D,quantity=2)
    c=charges(b)[0]
    request=submit('PMS Billing Request',property=h[0],reservation=b.name,charge_reference=c['name'],erp_revenue_account=revenue.name,invoice_date=D,due_date=D,tax_treatment='Reviewed No Tax',tax_review_reason='QA')
    inv=get_doc('Sales Invoice',get_list('Sales Invoice',filters={'source_doctype':request.doctype,'source_document':request.name},fields=['name'])[0]['name']).submit()
    rec=submit('Receipt',receipt_date=D,posting_date=D,purpose='Customer Receipt',currency='NGN',exchange_rate=1,payment_method='Cash',cash_account=cash.name,narration='Guest payment',lines=[dict(account=ar.name,entry_side='Credit',amount=50,party_type='Customer',party=customer.name,invoice_reference=inv.name,allocation_amount=50)])
    check=submit('PMS Cash Receipt Check',property=h[0],reservation=b.name,erp_receipt=rec.name,counted_cash=48,count_date=D,evidence='Physical count')
    assert check.variance==-2 and get_account_balance(cash.name)==130 and get_account_balance(ar.name)==0
    with pytest.raises(ValidationError):submit('PMS Charge Correction',property=h[0],reservation=b.name,charge_reference=c['name'],correction_date=D,reason='Already invoiced')


def test_corporate_payer_and_charge_integrity(integrated_hotel):
    from velora import get_list
    from velora_erp.finance.engine import get_account_balance
    h,ar,revenue,customer=integrated_hotel;current(h);b=book(h);checkin(h,b);audit(h)
    c=charges(b)[0];corporate=new_doc('Customer',customer_code='PMS-CORP',customer_name='Corporate Client',customer_group='PMSCG',customer_type='Company',control_account=ar.name).insert()
    with session_as(Session('desk',frozenset({'PMSOne Front Desk'}))):
        with pytest.raises(PermissionDenied):submit('PMS Corporate Billing Instruction',property=h[0],reservation=b.name,charge_reference=c['name'],corporate_customer=corporate.name,authorization_reference='PO123',authorization_evidence='Approved company guarantee')
    instruction=submit('PMS Corporate Billing Instruction',property=h[0],reservation=b.name,charge_reference=c['name'],corporate_customer=corporate.name,authorization_reference='PO123',authorization_evidence='Approved company guarantee')
    args=dict(property=h[0],reservation=b.name,charge_reference=c['name'],erp_revenue_account=revenue.name,invoice_date=D,due_date=D,tax_treatment='Reviewed No Tax',tax_review_reason='QA')
    with pytest.raises(ValidationError,match='corporate billing instruction'):submit('PMS Billing Request',**args)
    req=submit('PMS Billing Request',**args,corporate_instruction=instruction.name)
    assert req.erp_customer==corporate.name and req.amount==150
    inv=get_doc('Sales Invoice',get_list('Sales Invoice',filters={'source_doctype':req.doctype,'source_document':req.name},fields=['name'])[0]['name'])
    inv.party=customer.name
    with pytest.raises(ValidationError):inv.save()
    inv.reload();inv.submit()
    assert get_account_balance(ar.name,party_type='Customer',party=corporate.name)==150
    assert get_account_balance(ar.name,party_type='Customer',party=customer.name)==0
    assert get_account_balance(revenue.name)==-150
    with pytest.raises(ValidationError):instruction.cancel()


def test_maintenance_completion_releases_only_future_nights(hotel):
    h=hotel;current(h,Y);m=submit('PMS Room Maintenance',property=h[0],room=h[1][0],from_date=Y,to_date=END,issue_description='Repair',assigned_to='Engineer')
    audit(h,Y)
    with pytest.raises(ValidationError):book(h)
    result=submit('PMS Maintenance Completion',property=h[0],maintenance=m.name,completion_date=D,completion_notes='Repair and safety checks completed')
    assert result.released_nights==2
    assert len(slots(room_block=m.room_block))==1
    assert book(h).docstatus==1
    assert run_report('PMS Maintenance Schedule',{'property':h[0]}).rows[0].values['state']=='Completed'
    with pytest.raises(ValidationError):submit('PMS Maintenance Completion',property=h[0],maintenance=m.name,completion_date=D,completion_notes='Duplicate')


def test_kitchen_recipe_actual_native_stock_issue(integrated_hotel):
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
    mapping=new_doc('PMS Property Warehouse',property=h[0],erp_warehouse=wh.name,warehouse_purpose='Kitchen').insert()
    rate=new_doc('PMS Service Rate',property=h[0],service_name='Rice meal',service_category='Food and Beverage',unit_price=50).insert()
    recipe=submit('PMS Menu Recipe',property=h[0],service_rate=rate.name,effective_from=D,recipe_notes='Two stock units per portion',ingredients=[dict(erp_item=ingredient.name,quantity_per_serving=2)])
    order=new_doc('Restaurant Order',property=h[0],reservation=b.name,order_date=D,guest_count=1,service_mode='Room Service',service_confirmation='Delivered',items=[dict(service_rate=rate.name,quantity=2)]).insert()
    submit('PMS Kitchen Ticket',property=h[0],restaurant_order=order.name,prepared_date=D,kitchen_station='Kitchen',prepared_by='Chef',preparation_notes='Prepared')
    order.submit()
    submit('Stock Entry',stock_entry_type='Material Receipt',posting_date=D,warehouse=wh.name,lines=[dict(item_code=ingredient.name,quantity=10,basic_rate=10)])
    wrong=submit('Stock Entry',stock_entry_type='Material Issue',posting_date=D,warehouse=wh.name,lines=[dict(item_code=ingredient.name,quantity=3,expense_account=cogs.name)])
    with pytest.raises(ValidationError,match='Recipe quantities'):
        submit('PMS Kitchen Consumption',property=h[0],restaurant_order=order.name,erp_stock_entry=wrong.name,warehouse_mapping=mapping.name,evidence='Incorrect issue')
    wrong.cancel()
    request=submit('PMS Kitchen Issue Request',property=h[0],restaurant_order=order.name,warehouse_mapping=mapping.name,expense_account=cogs.name)
    request.reload();issue=get_doc('Stock Entry',request.issue_reference);assert issue.docstatus==0 and get_stock_balance(ingredient.name,wh.name)['qty']==10
    issue.lines[0].quantity=5
    with pytest.raises(ValidationError):issue.save()
    issue.reload();issue.submit()
    assert run_report('PMS Kitchen Issue Queue',{'property':h[0]}).rows[0].values['status']=='Submitted — verify consumption'
    cost=submit('PMS Kitchen Consumption',property=h[0],restaurant_order=order.name,erp_stock_entry=issue.name,warehouse_mapping=mapping.name,evidence='Reviewed kitchen issue')
    assert cost.actual_cost==40 and get_stock_balance(ingredient.name,wh.name)['qty']==6
    assert get_account_balance(asset.name)==60 and get_account_balance(cogs.name)==40
    assert run_report('PMS Kitchen Cost Evidence',{'property':h[0]}).rows[0].values['cost']==40
    with pytest.raises(ValidationError):submit('PMS Kitchen Consumption',property=h[0],restaurant_order=order.name,erp_stock_entry=issue.name,warehouse_mapping=mapping.name,evidence='Duplicate')

    result=run_report('PMS Restaurant Food Cost Analysis',{'property':h[0],'from_date':D,'to_date':D+timedelta(days=1)}).rows[0].values
    assert result['net']==100 and result['cost']==40 and result['contribution']==60 and result['food_cost_pct']==40
    with session_as(Session('desk',frozenset({'PMSOne Front Desk'}))):
        restricted=run_report('PMS Restaurant Food Cost Analysis',{'property':h[0],'from_date':D,'to_date':D+timedelta(days=1)}).rows[0].values
        assert restricted['cost'] is None and restricted['contribution'] is None
    submit('PMS Charge Correction',property=h[0],reservation=b.name,charge_reference=charges(b)[0]['name'],correction_date=D,reason='Unbilled order correction')
    corrected=run_report('PMS Restaurant Food Cost Analysis',{'property':h[0],'from_date':D,'to_date':D+timedelta(days=1)}).rows[0].values
    assert corrected['cost']==40 and corrected['contribution'] is None and corrected['food_cost_pct'] is None
