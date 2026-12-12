from datetime import date,timedelta
from decimal import Decimal
import pytest
import velora
from velora import new_doc,get_doc,get_list,db,Session,session_as
from velora.exceptions import ValidationError,PermissionDenied
from test_front_office import hotel,book,slots,D,END,event
from pmsone.operations import rows
from velora.reporting.runner import run_report
from velora.reporting.service import export_report

Y=D-timedelta(days=1)

def submit(dt,**kwargs):return new_doc(dt,**kwargs).insert().submit()
def current(h,day=D):return new_doc('Hotel Business Date',property=h[0],business_date=day).insert()
def audit(h,day=D):return submit('Night Audit',property=h[0],business_date=day)
def charges(b):
    with db.transaction():return rows('PMS Folio Charge',reservation=b.name)
def checkin(h,b,day=D,room=0):return submit('Check In',property=h[0],reservation=b.name,room=h[1][room],action_date=day)

def test_night_audit_snapshot_move_and_early_departure(hotel):
    h=hotel;bd=current(h,Y);b=book(h,start=Y,end=END)
    plan=get_doc('Rate Plan',h[3]);plan.base_rate=800;plan.save()
    checkin(h,b,Y);na=audit(h,Y);assert na.charge_total==100;assert len(charges(b))==1
    assert get_doc('Hotel Business Date',bd.name).business_date==D
    with pytest.raises(ValidationError):audit(h,Y)
    event(h,'Room Move',b,from_room=h[1][0],to_room=h[1][1],reason='Quiet room')
    assert [s['nightly_rate'] for s in slots(room=h[1][1]) if s['stay_date']==D]==[Decimal(150)]
    event(h,'Check Out',b,room=h[1][1],operational_checkout_note='Operational only')
    assert len(slots(reservation=b.name))==1;assert len(charges(b))==1
    assert book(h,which=(1,),start=D,end=END).docstatus==1

def test_audit_rejects_unresolved_arrivals_and_no_show(hotel):
    h=hotel;bd=current(h);b=book(h)
    with pytest.raises(ValidationError,match='Resolve expected arrivals'):audit(h)
    assert get_doc('Hotel Business Date',bd.name).business_date==D
    submit('PMS No Show',property=h[0],reservation=b.name,action_date=D,reason='Guest did not arrive')
    assert not slots(reservation=b.name)
    assert audit(h).charge_count==0
    assert not charges(b)

def test_property_date_and_tampering(hotel):
    h=hotel;bd=current(h);b=book(h);bd.business_date=Y
    with pytest.raises(ValidationError):bd.save()
    with pytest.raises(ValidationError):checkin(h,b,Y)
    checkin(h,b)
    with pytest.raises(ValidationError,match='Same-day'):event(h,'Check Out',b,room=h[1][0],operational_checkout_note='No day-use policy')
    r=get_doc('Room',h[1][0]);r.housekeeping_status='Dirty'
    with pytest.raises(ValidationError):r.save()
    with pytest.raises(ValidationError):new_doc('PMS Folio Charge',property=h[0],reservation=b.name,amount=500).insert()

def test_service_folio_charge_and_reports(hotel):
    h=hotel;current(h);b=book(h);checkin(h,b)
    rate=new_doc('PMS Service Rate',property=h[0],service_name='Laundry',service_category='Laundry',unit_price=25).insert()
    with session_as(Session('desk',frozenset({'PMSOne Front Desk'}))):
        order=submit('PMS Service Order',property=h[0],reservation=b.name,service_rate=rate.name,service_date=D,quantity=3,amount=99)
        assert order.amount==75
        assert run_report('PMS Folio Register',{'property':h[0]}).rows[0].values['charges']==75
        detail=run_report('PMS Folio Charge Detail',{'property':h[0]});assert detail.rows[0].values['amount']==75
        content,_=export_report('PMS Folio Charge Detail',{'property':h[0]});assert content.startswith(b'PK')
    assert len(charges(b))==1
    with pytest.raises(ValidationError):order.cancel()
    assert audit(h).charge_total==150
    assert sum(c['amount'] for c in charges(b))==225

def test_housekeeping_and_inspection(hotel):
    h=hotel;current(h);room=h[1][0]
    task=submit('Housekeeping Task',property=h[0],room=room,task_date=D,assigned_to='Housekeeper 1',completion_notes='Cleaned and checked',cleaning_type='Departure')
    submit('Room Inspection',property=h[0],room=room,housekeeping_task=task.name,inspection_date=D,result='Fail',findings='Linen needs changing')
    assert get_doc('Room',room).housekeeping_status=='Dirty'
    with pytest.raises(ValidationError):checkin(h,book(h))
    task=submit('Housekeeping Task',property=h[0],room=room,task_date=D,assigned_to='Housekeeper 1',completion_notes='Linen changed',cleaning_type='Departure')
    submit('Room Inspection',property=h[0],room=room,housekeeping_task=task.name,inspection_date=D,result='Pass',findings='Ready')
    assert get_doc('Room',room).housekeeping_status=='Inspected'

def test_events_and_guest_requests(hotel):
    h=hotel;current(h);b=book(h)
    venue=new_doc('Event Venue',property=h[0],venue_name='Ballroom',capacity=120).insert()
    kw=dict(property=h[0],venue=venue.name,event_name='Conference',event_date=END,start_minute=480,end_minute=720,attendees=100,contact_name='Coordinator')
    e=submit('Event Booking',**kw)
    with pytest.raises(ValidationError):submit('Event Booking',**{**kw,'start_minute':600,'end_minute':900})
    with pytest.raises(ValidationError):submit('Event Booking',**{**kw,'start_minute':720,'end_minute':900,'attendees':121})
    submit('Event Booking',**{**kw,'start_minute':720,'end_minute':900})
    e.cancel()
    req=new_doc('PMS Guest Request',property=h[0],reservation=b.name,request_date=D,request_type='Concierge',request_details='Airport transfer',assigned_to='Desk').insert()
    req.request_status='Resolved'
    with pytest.raises(ValidationError):req.save()
    req.reload();req.request_status='Resolved';req.resolution='Transfer confirmed';req.save()
    assert run_report('PMS Guest Request Queue').rows

def test_missing_erp_fails_closed(hotel):
    h=hotel;current(h);b=book(h);checkin(h,b);audit(h)
    with pytest.raises(ValidationError,match='Install VeloraERP'):
        new_doc('PMS Billing Request',property=h[0],reservation=b.name,charge_reference=charges(b)[0]['name'],erp_revenue_account='4000',invoice_date=D,due_date=D).insert()


def test_restaurant_order_and_daily_reporting(hotel):
    h=hotel;current(h);b=book(h);checkin(h,b)
    table=new_doc('Restaurant Table',property=h[0],outlet='Restaurant',table_number='T1',capacity=4).insert()
    rate=new_doc('PMS Service Rate',property=h[0],service_name='Dinner',service_category='Food and Beverage',unit_price=20).insert()
    drink=new_doc('PMS Service Rate',property=h[0],service_name='Juice',service_category='Food and Beverage',unit_price=5).insert()
    kwargs=dict(property=h[0],reservation=b.name,restaurant_table=table.name,order_date=D,guest_count=2,service_mode='Dine In',service_confirmation='Delivered',items=[dict(service_rate=rate.name,quantity=2),dict(service_rate=drink.name,quantity=3)])
    with pytest.raises(ValidationError):submit('Restaurant Order',**{**kwargs,'guest_count':5})
    order=submit('Restaurant Order',**kwargs);assert order.net_amount==55 and len(charges(b))==2
    assert audit(h).charge_total==150
    data=run_report('PMS Daily Revenue Analysis',{'property':h[0],'from_date':D,'to_date':D+timedelta(days=1)}).rows[0].values
    assert data['adr']==150 and data['total']==205 and data['room_nights']==1
    rack=run_report('PMS Current Room Rack',{'property':h[0]});assert rack.rows[0].values['occupancy']=='Occupied'
    assert run_report('PMS Restaurant Register').rows
