from datetime import timedelta
from decimal import Decimal
import pytest
from velora import new_doc,get_doc,session_as,Session
from velora.exceptions import ValidationError,PermissionDenied
from velora.reporting.runner import run_report
from velora.reporting.service import export_report
from test_front_office import hotel,book,slots,D,END
from test_erp_integration import integrated_hotel
from test_hospitality import current,checkin,submit


def test_contract_rates_and_extensions(integrated_hotel):
    h,ar,revenue,customer=integrated_hotel;current(h)
    prop,rooms,guest,ordinary=h
    plan=new_doc('Rate Plan',property=prop,room_type=get_doc('Room',rooms[0]).room_type,rate_plan_name='Corporate',base_rate=150,corporate_customer=customer.name).insert()
    other=new_doc('Guest Profile',guest_name='Other guest').insert()
    def agreement(g=guest,**kw):
        args=dict(property=prop,rate_plan=plan.name,guest=g,contract_reference='QA contract',valid_from=D,valid_to=END+timedelta(days=1),nightly_rate=80,authorization_evidence='QA authorised guest')
        return new_doc('PMS Corporate Rate Agreement',**dict(args,**kw)).insert()
    def booking(g=guest,**kw):
        args=dict(property=prop,guest=g,arrival_date=D,departure_date=END,reservation_rooms=[dict(room=rooms[0],rate_plan=plan.name,guests=1)])
        return new_doc('Reservation',**dict(args,**kw)).insert()
    draft=agreement()
    with pytest.raises(ValidationError,match='submitted corporate rate agreement'):booking()
    with session_as(Session('desk',frozenset({'PMSOne Front Desk'}))):
        with pytest.raises(PermissionDenied):agreement(other.name)
    draft.submit()
    with pytest.raises(ValidationError,match='Overlapping'):agreement()
    with pytest.raises(ValidationError,match='submitted corporate rate agreement'):booking(other.name)
    with pytest.raises(ValidationError,match='submitted corporate rate agreement'):booking(departure_date=END+timedelta(days=2))
    # Regular booking user need not have ERP Customer read permission.
    with session_as(Session('desk',frozenset({'PMSOne Front Desk'}))):
        b=booking().submit()
    assert b.total_amount==160 and b.reservation_rooms[0].corporate_rate_agreement==draft.name
    assert [x['nightly_rate'] for x in slots(reservation=b.name)]==[80,80]
    plan.base_rate=300;plan.save()
    assert [x['nightly_rate'] for x in slots(reservation=b.name)]==[80,80]
    checkin(h,b)
    ext=submit('PMS Stay Extension',property=prop,reservation=b.name,room=rooms[0],action_date=D,new_departure_date=END+timedelta(days=1),rate_plan=plan.name,reason='QA contract extension')
    assert ext.additional_amount==80 and ext.corporate_rate_agreement==draft.name
    assert [x['nightly_rate'] for x in slots(reservation=b.name)]==[80,80,80]
    with pytest.raises(ValidationError,match='submitted corporate rate agreement'):
        submit('PMS Stay Extension',property=prop,reservation=b.name,room=rooms[0],action_date=D,new_departure_date=END+timedelta(days=2),rate_plan=plan.name,reason='Outside term')
    plan.corporate_customer=None
    with pytest.raises(ValidationError,match='Create a new rate plan'):plan.save()
    unused=agreement(other.name);unused.submit();unused.cancel(reason='Withdrawn before use')
    with pytest.raises(ValidationError,match='submitted corporate rate agreement'):booking(other.name)


def test_repeat_guest_history(hotel):
    h=hotel; start=D-timedelta(days=3); departure=D-timedelta(days=2)
    past=book(h,(0,1),start=start,end=departure)
    for room in h[1][:2]:
        submit('Check In',property=h[0],reservation=past.name,room=room,action_date=start)
        submit('Check Out',property=h[0],reservation=past.name,room=room,action_date=departure,operational_checkout_note='QA')
    # Second reservation checks in, while a separate future booking does not.
    present=book(h,(2,));checkin(h,present,room=2)
    book(h,(0,),start=END,end=END+timedelta(days=1))
    filters=dict(property=h[0],from_date=start,to_date=END+timedelta(days=1))
    with session_as(Session('desk',frozenset({'PMSOne Front Desk'}))):
        r=run_report('PMS Repeat Guest History',filters).rows
        assert len(r)==1 and r[0].values['guest']==h[2] and r[0].values['visits']==2
        assert r[0].values['first']==start and r[0].values['last']==D
        assert export_report('PMS Repeat Guest History',filters)[0].startswith(b'PK')
        assert run_report('PMS Repeat Guest History',dict(filters,from_date=D)).rows[0].values['visits']==1
