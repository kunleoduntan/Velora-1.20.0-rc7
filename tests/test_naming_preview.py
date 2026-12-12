from fastapi.testclient import TestClient
from velora.api import create_app
from velora import db, new_doc
from velora.db.system import series
from sqlalchemy import select
from velora.settings import set_setting

ADMIN={"X-Velora-User":"boss","X-Velora-Roles":"System Manager"}

def test_preview_no_counter_consumption_and_skip_existing(site):
    c=TestClient(create_app(auto_init=False))
    name='Inspection Ticket'
    definition={'name':name,'module':'Quality','autoname':'series:IT-.YYYY.-.####','fields':[{'fieldname':'title','label':'Title','fieldtype':'Data'}]}
    assert c.post('/api/devtools/objects',json={'definition':definition},headers=ADMIN).status_code==200
    url='/api/devtools/naming-preview/Inspection%20Ticket?on=2026-12-03'
    before=c.get(url,headers=ADMIN); assert before.status_code==200,before.text
    assert before.json()['data']['example']=='IT-2026-0001'
    assert c.get(url,headers=ADMIN).json()['data']['current_counter']==0
    with db.transaction() as conn:
        assert conn.execute(select(series.c.current).where(series.c.name=='IT-2026-')).first() is None
        # Simulate an imported record ahead of the persisted counter.
        from velora.db.tables import get_table
        t=get_table(name)
        from datetime import datetime, timezone
        now=datetime.now(timezone.utc)
        conn.execute(t.insert().values(name='IT-2026-0001',title='Imported',owner='Administrator',creation=now,modified=now,modified_by='Administrator',docstatus=0))
    assert c.get(url,headers=ADMIN).json()['data']['example']=='IT-2026-0002'
    assert c.get(url,headers=ADMIN).json()['data']['current_counter']==0
    set_setting('naming.rules',{name:'ALT-.YYYY.-.#####'})
    assert c.get(url,headers=ADMIN).json()['data']['example']=='ALT-2026-00001'
    assert c.get(url,headers={'X-Velora-User':'outsider','X-Velora-Roles':'Guest'}).status_code==403
    assert c.get('/api/devtools/naming-preview/Inspection%20Ticket?on=bad',headers=ADMIN).status_code!=200


def test_standalone_override_uses_existing_counter_and_is_manager_only(site):
    c=TestClient(create_app(auto_init=False))
    name='Standalone Inspection'
    definition={'name':name,'module':'Quality','autoname':'series:BASE-.####','fields':[{'fieldname':'title','fieldtype':'Data'}]}
    assert c.post('/api/devtools/objects',json={'definition':definition},headers=ADMIN).status_code==200
    route='/api/devtools/naming-override/Standalone%20Inspection'
    guest={'X-Velora-User':'outsider','X-Velora-Roles':'Guest'}
    assert c.put(route,json={'pattern':'NEW-.###'},headers=guest).status_code==403
    for invalid in ('', 'bad', 'X-.##', 123, 'X-.####\n'):
        assert c.put(route,json={'pattern':invalid},headers=ADMIN).status_code!=200
    assert c.put(route,json={'pattern':'NEW-.###'},headers=ADMIN).status_code==200
    assert new_doc(name,title='First').insert().name=='NEW-001'
    assert new_doc(name,title='Second').insert().name=='NEW-002'
    assert c.put(route,json={'pattern':None},headers=ADMIN).status_code==200
    assert new_doc(name,title='Original').insert().name=='BASE-0001'
    assert c.put(route,json={'pattern':'NEW-.###'},headers=ADMIN).status_code==200
    assert new_doc(name,title='Third').insert().name=='NEW-003'
    assert c.post('/api/devtools/objects',json={'definition':{'name':'Field Named Object','module':'Quality','autoname':'field:title','fields':[{'fieldname':'title','fieldtype':'Data'}]}},headers=ADMIN).status_code==200
    assert c.put('/api/devtools/naming-override/Field%20Named%20Object',json={'pattern':'C-.###'},headers=ADMIN).status_code!=200
    assert c.post('/api/devtools/objects',json={'definition':{'name':'Local Child Number','module':'Quality','istable':True,'fields':[{'fieldname':'title','fieldtype':'Data'}]}},headers=ADMIN).status_code==200
    assert c.put('/api/devtools/naming-override/Local%20Child%20Number',json={'pattern':'CH-.###'},headers=ADMIN).status_code!=200
