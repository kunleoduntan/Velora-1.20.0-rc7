from datetime import timedelta
import pytest
from velora import new_doc,get_doc,Session,session_as
from velora.exceptions import ValidationError,PermissionDenied
from velora.reporting.runner import run_report
from velora.reporting.service import export_report
from test_front_office import hotel,book,D,END
from test_hospitality import submit,checkin


def test_loyalty_and_guest_preferences(hotel):
    h=hotel;prop,_,guest,_=h
    p=submit('PMS Loyalty Programme',property=prop,programme_name='Recognition',valid_from=D-timedelta(days=30),valid_to=D+timedelta(days=90),silver_visits=1,gold_visits=2,platinum_visits=3)
    kw=dict(property=prop,programme=p.name,guest=guest,enrolment_date=D-timedelta(days=5),consent_reference='Opt-in 1')
    with session_as(Session('desk',frozenset({'PMSOne Front Desk'}))):
        m=submit('PMS Loyalty Membership',**kw)
        with pytest.raises(ValidationError,match='already enrolled'):submit('PMS Loyalty Membership',**kw)
        pref=new_doc('PMS Guest Preference',property=prop,guest=guest,preference_category='Room Location',preference_value='Quiet Room',consent_reference='Opt-in 2').insert()
        with pytest.raises(ValidationError,match='active preference'):new_doc('PMS Guest Preference',property=prop,guest=guest,preference_category='Room Location',preference_value='High Floor',consent_reference='Opt-in 3').insert()
        pref.withdrawn=1;pref.save()
        pref.withdrawn=0
        with pytest.raises(ValidationError,match='cannot be reactivated'):pref.save()
        with pytest.raises(ValidationError,match='chosen category'):new_doc('PMS Guest Preference',property=prop,guest=guest,preference_category='Room Location',preference_value='Firm Pillow',consent_reference='Opt-in 4').insert()
        assert run_report('PMS Loyalty Recognition',dict(property=prop,as_of=D)).rows[0].values['tier']=='Member'
        b=book(h,(0,1));checkin(h,b,room=0);checkin(h,b,room=1)
        book(h,(2,))
        data=run_report('PMS Loyalty Recognition',dict(property=prop,as_of=D)).rows[0].values
        assert data['visits']==1 and data['tier']=='Silver'
        assert export_report('PMS Loyalty Recognition',dict(property=prop,as_of=D))[0].startswith(b'PK')
    m.cancel(reason='Withdrawn')
    assert not run_report('PMS Loyalty Recognition',dict(property=prop,as_of=D)).rows


def test_event_package_quote(hotel):
    prop=hotel[0]
    v=new_doc('Event Venue',property=prop,venue_name='Conference',capacity=100).insert()
    p=new_doc('PMS Event Package',property=prop,package_name='Meeting',venue=v.name,valid_from=D,valid_to=END+timedelta(days=1),min_attendees=10,max_attendees=80,flat_fee=100,per_attendee=25,inclusions='Venue and refreshments').insert()
    kw=dict(property=prop,venue=v.name,event_name='Meeting',event_date=END,start_minute=480,end_minute=720,attendees=20,contact_name='Coordinator',event_package=p.name)
    with pytest.raises(ValidationError,match='submitted event package'):submit('Event Booking',**kw)
    p.submit()
    with session_as(Session('desk',frozenset({'PMSOne Front Desk'}))):
        with pytest.raises(ValidationError,match='submitted event package'):submit('Event Booking',**dict(kw,attendees=81))
        b=submit('Event Booking',**dict(kw,package_quote=1,package_currency='USD'))
        assert b.package_quote==600 and b.package_currency=='NGN' and b.package_inclusions=='Venue and refreshments'
        with pytest.raises(ValidationError,match='already booked'):submit('Event Booking',**kw)
        old=submit('Event Booking',**dict(kw,event_package=None,start_minute=720,end_minute=900,package_quote=900))
        assert old.package_quote is None
        f=dict(property=prop,from_date=D,to_date=END+timedelta(days=1))
        data={r.values['booking']:r.values for r in run_report('PMS Event Commercial Register',f).rows}
        assert data[b.name]['quote']==600 and data[old.name]['quote'] is None
        assert export_report('PMS Event Commercial Register',f)[0].startswith(b'PK')
    p.per_attendee=99
    with pytest.raises(ValidationError):p.save()
    assert get_doc('Event Booking',b.name).package_quote==600
