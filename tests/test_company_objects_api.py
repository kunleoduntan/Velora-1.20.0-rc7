from fastapi.testclient import TestClient

from velora.api import create_app

ADMIN = {"X-Velora-User": "boss", "X-Velora-Roles": "System Manager"}


def test_company_object_manager_create_edit_archive_restore(site):
    client = TestClient(create_app(auto_init=False))
    definition = {
        "name": "Company Asset Card", "module": "Company Custom", "fields": [
            {"fieldname": "asset_title", "label": "Asset Title", "fieldtype": "Data", "required": True},
        ],
    }
    created = client.post("/api/devtools/objects", json={"definition": definition}, headers=ADMIN)
    assert created.status_code == 200, created.text
    assert created.json()["data"]["created"] == "Company Asset Card"

    listed = client.get("/api/devtools/objects", headers=ADMIN)
    assert listed.status_code == 200
    assert any(x["name"] == "Company Asset Card" for x in listed.json()["data"]["objects"])

    updated_definition = {**definition, "fields": definition["fields"] + [
        {"fieldname": "asset_location", "label": "Asset Location", "fieldtype": "Data"},
    ]}
    updated = client.put("/api/devtools/objects/Company%20Asset%20Card", json={"definition": updated_definition}, headers=ADMIN)
    assert updated.status_code == 200, updated.text
    assert updated.json()["data"]["updated"] == "Company Asset Card"

    archived = client.delete("/api/devtools/objects/Company%20Asset%20Card", headers=ADMIN)
    assert archived.status_code == 200, archived.text
    assert archived.json()["data"]["deleted"] == "Company Asset Card"
    assert not any(x["name"] == "Company Asset Card" for x in client.get("/api/devtools/objects", headers=ADMIN).json()["data"]["objects"])

    restored = client.post("/api/devtools/objects/Company%20Asset%20Card/restore", headers=ADMIN)
    assert restored.status_code == 200, restored.text
    assert restored.json()["data"]["restored"] == "Company Asset Card"
    assert any(x["name"] == "Company Asset Card" for x in client.get("/api/devtools/objects", headers=ADMIN).json()["data"]["objects"])


def test_automatic_document_catalogue_and_versions(site):
    client = TestClient(create_app(auto_init=False))
    name = 'Inspection Request'
    path = '/api/devtools/objects/Inspection%20Request'
    definition = {'name': name, 'module': 'Quality', 'fields': [{'fieldname':'title','label':'Title','fieldtype':'Data','in_list_view': True}],
                  'permissions': [{'role':'System Manager','read':True,'write':True,'create':True,'export':True}, {'role':'Inspector','read':True}]}
    def catalogue(headers=ADMIN):
        return {d['name']: d for d in client.get('/api/doctypes',headers=headers).json()['data']}
    def revision():
        return next(x['revision'] for x in client.get('/api/devtools/objects',headers=ADMIN).json()['data']['objects'] if x['name']==name)
    assert client.post('/api/devtools/objects',json={'definition':definition},headers=ADMIN).status_code == 200
    first=revision()
    assert catalogue()[name]['module']=='Quality' and catalogue()[name]['can_create']
    viewer={'X-Velora-User':'viewer','X-Velora-Roles':'Inspector'}
    assert not catalogue(viewer)[name]['can_create']
    assert name not in catalogue({'X-Velora-User':'outsider','X-Velora-Roles':'Guest'})
    meta=client.get('/api/meta/Inspection%20Request',headers=ADMIN).json()['data']
    assert meta['permissions']['create'] and meta['permissions']['export'] and meta['can_import']
    assert meta['fields'][0]['in_list_view']
    # The standard list and creation API operate without any bespoke UI or controller.
    create=client.post('/api/resource/Inspection%20Request',json={'title':'Initial inspection'},headers=ADMIN)
    assert create.status_code == 201, create.text
    changed={**definition,'module':'Operations','fields':[{'fieldname':'title','label':'Subject','fieldtype':'Data','in_list_view':True}]}
    assert client.put(path,json={'definition':changed,'expected_revision':first},headers=ADMIN).status_code==200
    assert catalogue()[name]['module']=='Operations'
    assert client.put(path,json={'definition':definition,'expected_revision':first},headers=ADMIN).status_code !=200
    versions=client.get(path+'/versions',headers=ADMIN).json()['data']
    assert len(versions)==1 and versions[0]['definition']['module']=='Quality'
    assert client.get(path+'/versions',headers=viewer).status_code==403
    result=client.post(path+'/restore-version',json={'id':versions[0]['id'],'expected_revision':revision()},headers=ADMIN)
    assert result.status_code==200,result.text
    assert catalogue()[name]['module']=='Quality'
    assert client.delete(path,headers=ADMIN).status_code==200
    assert name not in catalogue()
    assert client.post(path+'/restore',headers=ADMIN).status_code==200
    assert name in catalogue()


def test_hidden_and_child_types_not_in_navigation(site):
    client=TestClient(create_app(auto_init=False))
    for name, flags in [('Private Task',{'hide_from_menu':True}),('Inspection Item',{'istable':True})]:
        definition={'name':name,'module':'Quality','fields':[{'fieldname':'title','label':'Title','fieldtype':'Data'}],**flags}
        assert client.post('/api/devtools/objects',json={'definition':definition},headers=ADMIN).status_code==200
    docs=client.get('/api/doctypes',headers=ADMIN).json()['data']
    assert not {'Private Task','Inspection Item'} & {d['name'] for d in docs}
    assert {'Private Task','Inspection Item'} <= {d['name'] for d in client.get('/api/devtools/document-types',headers=ADMIN).json()['data']}
