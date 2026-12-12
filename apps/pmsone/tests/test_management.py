from datetime import timedelta
import pytest
from velora import new_doc,get_doc,get_list,db,Session,session_as
from velora.exceptions import PermissionDenied,ValidationError
from velora.reporting.runner import run_report
from velora.reporting.service import export_report
from test_front_office import hotel,book,D,END
from test_hospitality import current,checkin,submit,charges
from test_erp_integration import integrated_hotel
FORECAST='PMS Property and Room Category Forecast'
FINANCE='PMS ERP Cost Centre Performance'

def test_property_comparison(hotel):
    h=hotel;current(h);b=book(h)
    new_doc('Room Block',property=h[0],room=h[1][1],from_date=D,to_date=D+timedelta(days=1),reason='Maintenance').insert().submit()
    f=dict(from_date=D,to_date=END)
    def result():return next(x.values for x in run_report(FORECAST,f).rows if x.values['property']==h[0])
    r=result();assert r['capacity']==5 and r['booked']==2 and r['occupancy']==40 and r['net']==250 and r['adr']==125 and r['revpar']==50
    p=new_doc('Hospitality Property',property_code='H2',property_name='Other',currency='USD').insert();new_doc('Hotel Business Date',property=p.name,business_date=D).insert()
    t=new_doc('Room Type',property=p.name,type_name='Suite',max_guests=2).insert();new_doc('Room',property=p.name,room_type=t.name,room_number='201').insert()
    assert {x.values['currency'] for x in run_report(FORECAST,f).rows}=={'USD','NGN'}
    assert len(run_report(FORECAST,dict(f,property=p.name)).rows)==1
    assert export_report(FORECAST,f)[0].startswith(b'PK')
    with session_as(Session('desk',frozenset({'PMSOne Front Desk'}))):
        with pytest.raises(PermissionDenied):run_report(FORECAST,f)
    with session_as(Session('auditor',frozenset({'PMSOne Auditor'}))):assert len(run_report(FORECAST,f).rows)==2
    from velora.db.tables import get_table
    from sqlalchemy import update
    with db.transaction() as conn:
        t=get_table('PMS Room Night');conn.execute(update(t).where(t.c.reservation==b.name).values(nightly_rate=None))
    r=result();assert r['unknown']==2 and r['net'] is None and r['adr'] is None and r['revpar'] is None
    assert not run_report(FINANCE,f).rows


def test_posted_cost_centre(integrated_hotel):
    h,ar,revenue,customer=integrated_hotel;current(h);b=book(h);checkin(h,b)
    rate=new_doc('PMS Service Rate',property=h[0],service_name='Laundry',service_category='Laundry',unit_price=150).insert()
    submit('PMS Service Order',property=h[0],reservation=b.name,service_rate=rate.name,service_date=D,quantity=1)
    c=charges(b)[0]
    req=submit('PMS Billing Request',property=h[0],reservation=b.name,charge_reference=c['name'],erp_revenue_account=revenue.name,invoice_date=D,due_date=D,tax_treatment='Reviewed No Tax',tax_review_reason='QA')
    inv=get_doc('Sales Invoice',get_list('Sales Invoice',filters={'source_document':req.name,'source_doctype':req.doctype},fields=['name'])[0]['name'])
    centre=new_doc('Cost Centre',cost_centre_code='HOTEL-LAUNDRY',cost_centre_name='Laundry').insert()
    inv.lines[0].cost_centre=centre.name;inv.save();inv.submit()
    f=dict(from_date=D,to_date=D+timedelta(days=1))
    def result():return {r.values['centre']:r.values for r in run_report(FINANCE,f).rows}
    r=result()[centre.name];assert r['income']==150 and r['expense'] is None and r['movement'] is None
    assert r['property'] is None
    mapping=submit('PMS Property Cost Centre',property=h[0],erp_cost_centre=centre.name,department='Laundry',effective_from=D,evidence='Dedicated centre allocation QA')
    r=result()[centre.name];assert r['property']==h[0] and r['department']=='Laundry'
    earlier=run_report(FINANCE,dict(from_date=D-timedelta(days=1),to_date=D+timedelta(days=1)))
    assert next(x.values for x in earlier.rows if x.values['centre']==centre.name)['property'] is None
    with pytest.raises(ValidationError):mapping.cancel()
    with pytest.raises(ValidationError):new_doc('PMS Property Cost Centre',property=h[0],erp_cost_centre=centre.name,department='Other',effective_from=D,evidence='Duplicate').insert()
    new_doc('Account Group',group_code='PMSEXP',group_name='Expenses',root_type='Expense',is_group=0).insert()
    asset=new_doc('Account',account_code='1300',account_name='Inventory',account_group='PMSASSET',account_type='INVENTORY').insert()
    cogs=new_doc('Account',account_code='5100',account_name='Laundry Cost',account_group='PMSEXP',account_type='COST_OF_SALES').insert()
    gain=new_doc('Account',account_code='4100',account_name='Stock Receipt Gain',account_group='PMSINCOME',account_type='OTHER_INCOME').insert()
    new_doc('Account Group',group_code='PMSGRNI',group_name='Goods received liability',root_type='Liability',is_group=0).insert()
    grni=new_doc('Account',account_code='2200',account_name='GRNI',account_group='PMSGRNI',account_type='ACCRUAL').insert()
    loss=new_doc('Account',account_code='5200',account_name='Stock Loss',account_group='PMSEXP',account_type='OPERATING_EXPENSE').insert()
    ppv=new_doc('Account',account_code='5300',account_name='Price Variance',account_group='PMSEXP',account_type='OPERATING_EXPENSE').insert()
    new_doc('Inventory Settings',settings_name='Laundry settings',default_inventory_asset_account=asset.name,goods_received_not_invoiced_account=grni.name,cost_of_goods_sold_account=cogs.name,stock_adjustment_gain_account=gain.name,stock_adjustment_loss_account=loss.name,purchase_price_variance_account=ppv.name).insert()
    item=new_doc('Inventory Item',name='LAUNDRY-1',item_name='Detergent',stock_uom='Each',tracking_mode='None',standard_rate=10,expense_account=cogs.name).insert()
    wh=new_doc('Warehouse',warehouse_name='Laundry').insert()
    submit('Stock Entry',stock_entry_type='Material Receipt',posting_date=D,warehouse=wh.name,lines=[dict(item_code=item.name,quantity=10,basic_rate=10)])
    issue=submit('Stock Entry',stock_entry_type='Material Issue',posting_date=D,warehouse=wh.name,cost_centre=centre.name,lines=[dict(item_code=item.name,quantity=4,expense_account=cogs.name,cost_centre=centre.name)])
    r=result()[centre.name];assert r['income']==150 and r['expense']==40 and r['movement']==110
    assert export_report(FINANCE,f)[0].startswith(b'PK')
    with session_as(Session('manager',frozenset({'PMSOne Manager'}))):
        with pytest.raises(PermissionDenied):result()
    issue.cancel();r=result()[centre.name];assert r['expense'] is None and r['movement'] is None
    inv.cancel();r=result().get(centre.name);assert r is None or (r['income']==0 and r['movement'] is None)
