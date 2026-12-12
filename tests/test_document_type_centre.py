from fastapi.testclient import TestClient
from velora.api import create_app
from velora.meta.registry import registry
from velora.settings import get_setting
from velora import new_doc, get_doc
from velora.meta.spec import DocType

ADMIN = {"X-Velora-User":"boss", "X-Velora-Roles":"System Manager"}
SALES = {"X-Velora-User":"sam", "X-Velora-Roles":"Sales User"}
BASE = "/api/devtools/objects"

def definition(name, **kw):
    return {"name": name, "module": "Custom", "fields":[{"fieldname":"title", "fieldtype":"Data"}], **kw}

def test_catalogue_includes_children_without_expanding_sidebar(site):
    c = TestClient(create_app(auto_init=False))
    assert c.get('/api/devtools/document-types',headers=SALES).status_code == 403
    rows = c.get('/api/devtools/document-types',headers=ADMIN).json()['data']
    assert any(x['is_child'] for x in rows)
    assert {x['name'] for x in rows} == {x.name for x in registry.all()}
    assert not ({x['name'] for x in rows if x['is_child']} & {x['name'] for x in c.get('/api/doctypes',headers=ADMIN).json()['data']})

def test_preview_is_read_only_and_validates_relationships(site):
    c = TestClient(create_app(auto_init=False))
    d = definition('Preview Object')
    before = get_setting('meta.company_doctypes')
    r = c.post(BASE+'/preview',json={'definition':d},headers=ADMIN)
    assert r.status_code == 200, r.text
    assert r.json()['data']['added_fields'] == ['title']
    assert not registry.exists(d['name']) and get_setting('meta.company_doctypes') == before
    d['fields'].append({'fieldname':'other','fieldtype':'Link','options':'Missing Target'})
    assert c.post(BASE+'/preview',json={'definition':d},headers=ADMIN).status_code != 200
    assert c.post(BASE+'/preview',json={'definition':d},headers=SALES).status_code == 403
    assert c.post(BASE+'/preview',json={'definition':{'name':'Malformed','fields':'no'}},headers=ADMIN).status_code != 200

def test_permissions_and_zero_defaults_survive_roundtrip_and_edit(site):
    c = TestClient(create_app(auto_init=False))
    d = definition('Local Document',description='Saved description',permissions=[{'role':'Sales User','read':True,'create':True,'write':True,'permlevel':0},{'role':'System Manager','read':True,'permlevel':1}])
    d['fields'].append({'fieldname':'quantity','fieldtype':'Int','default':0})
    r = c.post(BASE,json={'definition':d},headers=ADMIN)
    assert r.status_code == 200,r.text
    stored = c.get(BASE,headers=ADMIN).json()['data']['objects'][0]['definition']
    assert stored['description'] == d['description'] and stored['fields'][1]['default'] == 0
    assert stored['permissions'][0]['create'] and stored['permissions'][1]['permlevel'] == 1
    assert c.get('/api/meta/Local%20Document',headers=SALES).status_code == 200
    doc = new_doc('Local Document',title='Preserve').insert()
    stored['fields'].append({'fieldname':'notes','fieldtype':'Text'})
    r = c.put(BASE+'/Local%20Document',json={'definition':stored},headers=ADMIN)
    assert r.status_code == 200,r.text
    assert get_doc('Local Document',doc.name).title == 'Preserve'
    assert c.get('/api/meta/Local%20Document',headers=SALES).status_code == 200

def test_archive_child_reference_and_exact_name_reuse_blocked(site):
    c = TestClient(create_app(auto_init=False))
    child = definition('Local Detail',istable=True)
    parent = definition('Local Header');parent['fields'].append({'fieldname':'details','fieldtype':'Table','options':'Local Detail'})
    for d in (child,parent):
        r=c.post(BASE,json={'definition':d},headers=ADMIN);assert r.status_code==200,r.text
    assert c.delete(BASE+'/Local%20Detail',headers=ADMIN).status_code != 200
    assert c.delete(BASE+'/Local%20Header',headers=ADMIN).status_code == 200
    assert c.post(BASE,json={'definition':parent},headers=ADMIN).status_code != 200
    assert c.post(BASE+'/Local%20Header/restore',headers=ADMIN).status_code == 200

def test_removed_column_cannot_be_reinterpreted_and_lifecycle_stable(site):
    c=TestClient(create_app(auto_init=False));d=definition('Retained Object')
    d['fields'].append({'fieldname':'old_value','fieldtype':'Data'})
    assert c.post(BASE,json={'definition':d},headers=ADMIN).status_code==200
    doc=new_doc(d['name'],title='Old',old_value='Keep').insert()
    route=BASE+'/Retained%20Object'
    revised=definition(d['name'])
    assert c.put(route,json={'definition':revised},headers=ADMIN).status_code==200
    revised['fields'].append({'fieldname':'old_value','fieldtype':'Int'})
    assert c.put(route,json={'definition':revised},headers=ADMIN).status_code!=200
    assert c.put(route,json={'definition':definition(d['name'],istable=True)},headers=ADMIN).status_code!=200
    assert get_doc(d['name'],doc.name).title=='Old'

def test_bulk_customization_validates_all_changes_before_writing(site):
    c=TestClient(create_app(auto_init=False));route='/api/property-setters/Customer/bulk'
    good={'fieldname':'customer_name','property':'label','value':'Trading Name'}
    bad={'fieldname':'no_such_field','property':'label','value':'Bad'}
    before=get_setting('meta.property_setters.Customer')
    assert c.post(route,json={'changes':[good,bad]},headers=ADMIN).status_code!=200
    assert get_setting('meta.property_setters.Customer')==before
    assert c.post(route,json={'changes':[good]},headers=SALES).status_code==403
    assert c.post(route,json={'changes':[good,{'fieldname':'customer_name','property':'description','value':'A name'}]},headers=ADMIN).status_code==200
    assert registry.get('Customer').get_field('customer_name').label=='Trading Name'
    assert registry.get('Customer').get_field('customer_name').description=='A name'

def test_definition_preserves_false_default_and_import_permission():
    d=definition('Definition Test',permissions=[{'role':'Clerk','import':True}],fields=[{'fieldname':'enabled','fieldtype':'Check','default':False}])
    meta=DocType.from_dict(d)
    result=meta.to_definition()
    assert result['fields'][0]['default'] is False
    assert result['permissions'][0]['import'] is True
