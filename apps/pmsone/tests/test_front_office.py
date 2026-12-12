from datetime import date,timedelta
from decimal import Decimal
import pytest
import velora
from velora import new_doc,get_doc,db,session_as,Session
from velora.exceptions import ValidationError,PermissionDenied
from pmsone.operations import rows

D=date.today(); END=D+timedelta(days=2)
@pytest.fixture
def hotel(tmp_path):
    velora.init(velora.configure(db_url=f'sqlite:///{tmp_path}/pms.db',apps=['pmsone'],developer_mode=True)); velora.migrate()
    from pmsone.setup import ensure_roles
    ensure_roles();ensure_roles()
    p=new_doc('Hospitality Property',property_code='H1',property_name='Hotel',currency='NGN').insert()
    t=new_doc('Room Type',property=p.name,type_name='Deluxe',max_guests=2).insert()
    rooms=[new_doc('Room',property=p.name,room_type=t.name,room_number=str(n)).insert().name for n in (101,102,103)]
    guest=new_doc('Guest Profile',guest_name='Guest').insert()
    plan=new_doc('Rate Plan',property=p.name,room_type=t.name,rate_plan_name='Standard',base_rate=100,seasons=[{'from_date':D,'to_date':D+timedelta(days=1),'rate':150}]).insert()
    yield p.name,rooms,guest.name,plan.name
    velora.shutdown()

def book(h,which=(0,),start=D,end=END,submit=True):
    p,rr,g,plan=h
    r=new_doc('Reservation',property=p,guest=g,arrival_date=start,departure_date=end,reservation_rooms=[{'room':rr[i],'rate_plan':plan,'guests':2} for i in which]).insert()
    return r.submit() if submit else r

def slots(**kw):
    with db.transaction():return rows('PMS Room Night',**kw)

def event(h,dt,b,**kw):return new_doc(dt,property=h[0],reservation=b.name,action_date=D,**kw).insert().submit()

def test_rate_and_lifecycle(hotel):
    h=hotel;b=book(h);assert b.total_amount==Decimal(250);assert len(slots(reservation=b.name))==2
    event(h,'Check In',b,room=h[1][0]);assert get_doc('Room',h[1][0]).current_reservation==b.name
    event(h,'Room Move',b,from_room=h[1][0],to_room=h[1][1],reason='Guest request');assert len(slots(room=h[1][1],reservation=b.name))==2
    event(h,'Check Out',b,room=h[1][1],operational_checkout_note='Billing not implemented in this release');r=get_doc('Room',h[1][1]);assert not r.current_reservation and r.housekeeping_status=='Dirty'
    with pytest.raises(ValidationError):b.cancel()

def test_overlap_atomic_rollback(hotel):
    h=hotel;b=book(h,(1,));candidate=book(h,(0,1),submit=False)
    with pytest.raises(ValidationError):candidate.submit()
    assert not slots(reservation=candidate.name);assert get_doc('Reservation',candidate.name).docstatus==0
    assert len(slots(reservation=b.name))==2

def test_cancel_and_back_to_back(hotel):
    b=book(hotel);other=book(hotel,start=END,end=END+timedelta(days=1));assert len(slots(reservation=other.name))==1
    b.cancel();assert not slots(reservation=b.name);assert book(hotel).docstatus==1

def test_block(hotel):
    p,rr,_,_=hotel;block=new_doc('Room Block',property=p,room=rr[0],from_date=D,to_date=END,reason='Repair').insert().submit()
    with pytest.raises(ValidationError):book(hotel)
    block.cancel();assert book(hotel).docstatus==1

def test_restrictions(hotel):
    new_doc('Rate Restriction',rate_plan=hotel[3],from_date=D,to_date=END,stop_sell=1).insert()
    with pytest.raises(ValidationError):book(hotel)

def test_permission_and_tampering(hotel):
    h=hotel
    with session_as(Session('auditor',frozenset({'PMSOne Auditor'}))):
        with pytest.raises(PermissionDenied):book(h)
    with session_as(Session('desk',frozenset({'PMSOne Front Desk'}))):
        b=book(h);event(h,'Check In',b,room=h[1][0])
    r=get_doc('Room',h[1][0]);r.current_reservation=None
    with pytest.raises(ValidationError):r.save()
    with pytest.raises(ValidationError):get_doc('PMS Room Night',slots(reservation=b.name)[0]['name']).delete()

def test_reports_and_hubs(hotel):
    from velora.reporting.runner import run_report
    from velora.app_hubs import visible_app_hubs
    book(hotel)
    for name in ('PMS Room Status','PMS Reservation Register'):assert run_report(name) is not None
    hubs=visible_app_hubs(velora.registry,lambda x:True,lambda x:True)
    seen={n for hub in hubs for group in hub['groups'] for n in group['doctypes']}
    assert seen=={d.name for d in velora.registry.all() if not d.istable and not d.hide_from_menu}

def test_concurrent_confirmation(hotel):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    a,b=book(hotel,submit=False),book(hotel,submit=False);barrier=Barrier(2)
    def attempt(name):
        doc=get_doc('Reservation',name);barrier.wait(timeout=10)
        try:doc.submit();return True
        except ValidationError:return False
    with ThreadPoolExecutor(max_workers=2) as pool: results=list(pool.map(attempt,[a.name,b.name]))
    assert sorted(results)==[False,True];assert len(slots(room=hotel[1][0]))==2

def test_native_install(tmp_path):
    from velora.workspace import Workspace
    from velora.site import Site,use
    from velora.apps import install_app
    from velora.db.system import role_definition
    from sqlalchemy import select
    ws=Workspace.create(tmp_path/'workspace');ws.register_app('pmsone')
    site=Site('install',f'sqlite:///{tmp_path}/install.db');site.load()
    try:
        install_app(ws,site,'pmsone')
        with use(site):
            assert 'pmsone' in site.installed_apps()
            with db.transaction() as conn:assert 'PMSOne Front Desk' in set(conn.execute(select(role_definition.c.name)).scalars())
            assert new_doc('Hospitality Property',property_code='H1',property_name='Hotel',currency='NGN').insert().name
    finally:site.dispose()

def test_availability_excel(hotel):
    from velora.reporting.runner import run_report
    from velora.reporting.service import export_report
    book(hotel)
    filters={'property':hotel[0],'from_date':D,'to_date':END}
    with session_as(Session('desk',frozenset({'PMSOne Front Desk'}))):
        result=run_report('PMS Room Availability',filters)
        assert [x.values['availability'] for x in result.rows]==['Unavailable','Available','Available']
        content,name=export_report('PMS Room Availability',filters);assert content.startswith(b'PK')


def test_cancelled_reservation_excluded_from_active_views(hotel):
    from pmsone.hospitality import visible_records
    from velora.reporting.runner import run_report
    h=hotel;b=book(h);other=book(h,(1,));b.cancel(reason='QA cancellation')
    assert get_doc('Reservation',b.name).docstatus==2
    assert not slots(reservation=b.name)
    assert [x.name for x in visible_records('Reservation',h[0])]==[other.name]
    summary=run_report('PMS Reservation Register')
    assert sum(r.values['m_0'] for r in summary.rows if r.type=='data')==1
    calendar=run_report('PMS Booking Calendar Detail',{'property':h[0],'from_date':D,'to_date':END})
    assert all(r.values['reservation']!=b.name for r in calendar.rows)
    assert sum(r.values['state']=='Reserved' for r in calendar.rows)==2
    with pytest.raises(ValidationError,match='active reservation'):
        run_report('PMS Guest Folio Settlement',{'property':h[0],'reservation':b.name})
    assert book(h).docstatus==1
