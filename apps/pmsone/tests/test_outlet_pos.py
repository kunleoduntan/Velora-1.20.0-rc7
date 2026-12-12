from datetime import timedelta
from decimal import Decimal
import json
import pytest
from velora import new_doc, get_doc, session_as, Session
from velora.exceptions import ValidationError, PermissionDenied
from velora.reporting.runner import run_report
from velora.reporting.service import export_report
from test_front_office import hotel, book, D
from test_hospitality import current, checkin, charges, submit


def test_native_pos_draft_and_day_closure(hotel):
    from fastapi.testclient import TestClient
    from velora.api.app import create_app
    h=hotel;current(h);b=book(h);checkin(h,b)
    menu=new_doc('PMS Service Rate',property=h[0],service_name='Meal',service_category='Food and Beverage',unit_price=25).insert()
    new_doc('PMS Service Rate',property=h[0],service_name='Laundry',service_category='Laundry',unit_price=30).insert()
    new_doc('PMS Service Rate',property=h[0],service_name='Retired meal',service_category='Food and Beverage',unit_price=10,active=0).insert()
    other=new_doc('Hospitality Property',property_name='Other',property_code='OTH',currency='NGN').insert()
    new_doc('PMS Service Rate',property=other.name,service_name='Other meal',service_category='Food and Beverage',unit_price=40).insert()
    api=TestClient(create_app(auto_init=False));desk={'X-Velora-User':'desk','X-Velora-Roles':'PMSOne Front Desk'}
    resp=api.get('/api/resource/PMS%20Service%20Rate',headers=desk,params={'filters':json.dumps([['property','=',h[0]],['active','=',1],['service_category','=','Food and Beverage']]),'fields':json.dumps(['name','service_name','unit_price']),'limit':100,'order_by':'name asc'})
    assert resp.status_code==200 and [x['name'] for x in resp.json()['data']]==[menu.name]
    payload=dict(property=h[0],customer_mode='Resident',reservation=b.name,order_date=D.isoformat(),guest_count=1,service_mode='Room Service',items=[dict(service_rate=menu.name,quantity=2)])
    resp=api.post('/api/resource/Restaurant%20Order',headers=desk,json=payload)
    assert resp.status_code==201,resp.text
    order=get_doc('Restaurant Order',resp.json()['data']['name']);assert order.docstatus==0 and order.net_amount==50 and not charges(b)
    with pytest.raises(ValidationError,match='actual service delivery'):order.submit()
    with pytest.raises(ValidationError,match='open restaurant orders'):new_doc('Night Audit',property=h[0],business_date=D).insert()
    submit('PMS Kitchen Ticket',property=h[0],restaurant_order=order.name,prepared_date=D,kitchen_station='Kitchen',prepared_by='Chef',preparation_notes='Prepared')
    with pytest.raises(ValidationError,match='linked kitchen ticket'):order.delete()
    order.reload();order.service_confirmation='Delivered to guest';order.save();order.submit()
    assert charges(b)[0]['amount']==50
    report=run_report('PMS Restaurant Food Cost Analysis',{'property':h[0],'from_date':D,'to_date':D+timedelta(days=1)})
    assert report.rows[0].values['cost'] is None and report.rows[0].values['contribution'] is None
    content,_=export_report('PMS Restaurant Food Cost Analysis',{'property':h[0],'from_date':D,'to_date':D+timedelta(days=1)});assert content.startswith(b'PK')
    with session_as(Session('auditor',frozenset({'PMSOne Auditor'}))):
        with pytest.raises(PermissionDenied):new_doc('Restaurant Order',**{**payload,'order_date':D}).insert()
    submit('Night Audit',property=h[0],business_date=D)
