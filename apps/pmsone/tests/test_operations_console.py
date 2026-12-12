from datetime import timedelta
import pytest
from velora import new_doc,get_doc,Session,session_as
from velora.exceptions import ValidationError,PermissionDenied,DuplicateEntryError
from velora.app_runtime import inspect_app_extensions,resolve_declared_asset
from velora.reporting.runner import run_report
from test_front_office import hotel,book,D
from test_hospitality import current,checkin

def test_console_registration_and_access(hotel):
    from fastapi.testclient import TestClient
    from velora.api.app import create_app
    p=hotel[0]; current(hotel); b=book(hotel);checkin(hotel,b)
    c=new_doc('PMS Operations Console',property=p).insert()
    with pytest.raises(DuplicateEntryError):new_doc('PMS Operations Console',property=p).insert()
    p2=new_doc('Hospitality Property',property_code='H2',property_name='Other',currency='NGN').insert()
    c.property=p2.name
    with pytest.raises(ValidationError):c.save()
    manifest=inspect_app_extensions('pmsone');assert len(manifest['frontend_assets'])==2
    assert all(resolve_declared_asset('pmsone',a['path'])[0].is_file() for a in manifest['frontend_assets'])
    with session_as(Session('auditor',frozenset({'PMSOne Auditor'}))):
        assert get_doc(c.doctype,c.name).property==p
        with pytest.raises(PermissionDenied):new_doc(c.doctype,property=p2.name).insert()
    api=TestClient(create_app(auto_init=False));headers={'X-Velora-User':'desk','X-Velora-Roles':'PMSOne Front Desk'}
    data=api.get('/api/app-extensions',headers=headers).json()['data'];assert any(a['name']=='pmsone' and len(a['frontend_assets'])==2 for a in data)
    for a in manifest['frontend_assets']:
        assert api.get('/api/app-assets/pmsone/'+a['path'],headers=headers).status_code==200
    assert api.get('/api/app-assets/pmsone/hooks.py',headers=headers).status_code!=200
    r=api.post('/api/report/PMS%20Current%20Room%20Rack/run',headers=headers,json={'filters':{'property':p}})
    assert r.status_code==200 and any(x['values']['reservation']==b.name for x in r.json()['data']['rows'])
    denied=api.post('/api/report/PMS%20Current%20Room%20Rack/run',headers={'X-Velora-User':'guest','X-Velora-Roles':'Guest'},json={'filters':{'property':p}})
    assert denied.status_code==403
    cal=run_report('PMS Booking Calendar Matrix',{'property':p,'from_date':D,'to_date':D+timedelta(days=2)})
    assert cal.rows[0].links['d'+D.strftime('%Y%m%d')]['name']==b.name
