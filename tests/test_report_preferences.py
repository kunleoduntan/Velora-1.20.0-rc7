import pytest
from velora.reporting.preferences import get_layout, save_layout
from velora.permissions import Session, session_as
from velora.exceptions import ValidationError, PermissionDenied
from fastapi.testclient import TestClient
from velora.api import create_app


def test_private_layout_and_update(site):
    with session_as(Session('alice')):
        assert get_layout('Stock Ledger') is None
        save_layout('Stock Ledger',{'order':['item','item','warehouse'],'widths':{'item':200},'freezeCount':2,'visibility':{'empty':False}})
        assert get_layout('Stock Ledger')['order']==['item','warehouse']
        assert get_layout('Stock Ledger')['freezeCount']==2
        save_layout('Stock Ledger',{'freezeCount':0})
        assert not get_layout('Stock Ledger')['freezeFirst']
    with session_as(Session('bob')):
        assert get_layout('Stock Ledger') is None
    with session_as(Session('Guest')):
        with pytest.raises(PermissionDenied): get_layout('Stock Ledger')


def test_invalid_layout_and_api_identity(site):
    for invalid in [{'widths':{'item':True}},{'freezeCount':9},{'visibility':{'item':'false'}},{'order':[None]}]:
        with pytest.raises(ValidationError): save_layout('test',invalid)
    c=TestClient(create_app(auto_init=False))
    a={'X-Velora-User':'alice'};b={'X-Velora-User':'bob'}
    r=c.post('/api/report-layout',headers=a,json={'key':'Stock','layout':{'freezeCount':3},'owner':'bob'})
    assert r.status_code==200,r.text
    assert c.get('/api/report-layout?key=Stock',headers=a).json()['data']['freezeCount']==3
    assert c.get('/api/report-layout?key=Stock',headers=b).json()['data'] is None


def test_drilldown_preserves_original_values_and_totals():
    from velora.reporting import ReportBuilder, Column
    rb=ReportBuilder('Test',[Column('source','Source'),Column('amount','Amount','Currency')])
    rb.row({'source':'Customer C-1','amount':20},links={'source':{'doctype':'Customer','name':'C-1'}})
    rb.total()
    r=rb.build().to_dict()
    assert r['rows'][0]['links']['source']=={'doctype':'Customer','name':'C-1'}
    assert r['rows'][0]['values']['source']=='Customer C-1'
    assert r['rows'][1]['values']['amount']==20 and 'links' not in r['rows'][1]
    with pytest.raises(ValidationError): rb.row({'source':'x'},links={'source':{'doctype':'Customer','name':'new'}})


def test_advanced_filters_never_hide_required():
    from velora.reporting.definition import ReportDef
    d=ReportDef.from_dict({'name':'Test','filters':[{'fieldname':'optional','advanced':True},{'fieldname':'required','required':True,'advanced':True}]})
    assert d.to_dict()['filters'][0]['advanced'] is True
    assert d.to_dict()['filters'][1]['advanced'] is False


def test_visual_dashboard_private_and_validated(site):
    from velora.reporting.preferences import visual_key
    key=visual_key('finance')
    with session_as(Session('alice')):
        assert get_layout(key) is None
        layout={'order':['Trial Balance','Cash Outlook','Trial Balance'],'widths':{'Cash Outlook':2}}
        assert save_layout(key,layout)=={'order':['Trial Balance','Cash Outlook'],'widths':{'Cash Outlook':2}}
        assert get_layout(key)['widths']['Cash Outlook']==2
        for bad in [{'order':['A']*5},{'order':['A'],'widths':{'B':1}},{'order':['A'],'widths':{'A':True}},{'order':['A'],'widths':{'A':3}}]:
            with pytest.raises(ValidationError): save_layout(key,bad)
        assert get_layout(key)['order']==['Trial Balance','Cash Outlook']
    with session_as(Session('bob')):
        assert get_layout(key) is None
    with session_as(Session('Guest')):
        with pytest.raises(PermissionDenied): get_layout(key)


def test_visual_dashboard_height_persistence_and_rejection(site):
    from velora.reporting.preferences import visual_key
    key = visual_key('hr')
    with session_as(Session('alice')):
        layout = {'order': ['Headcount Analysis', 'Leave Utilisation'], 'widths': {'Leave Utilisation': 2}, 'heights': {'Headcount Analysis': 320, 'Leave Utilisation': 640}}
        assert save_layout(key, layout) == layout
        assert get_layout(key) == layout
        for heights in [{'Other': 320}, {'Leave Utilisation': True}, {'Leave Utilisation': 500}, {'Leave Utilisation': '320'}, {'Leave Utilisation': 0}, None]:
            with pytest.raises(ValidationError):
                save_layout(key, {**layout, 'heights': heights})
            assert get_layout(key) == layout
        legacy = {'order': ['Headcount Analysis'], 'widths': {'Headcount Analysis': 1}}
        assert save_layout(key, legacy) == legacy
    with session_as(Session('bob')):
        assert get_layout(key) is None


def test_company_dashboard_publish_read_and_private_namespace(site):
    from velora.reporting.preferences import company_layout, publish_company_layout, SHARED_PREFIX
    from velora.permissions import ADMINISTRATOR
    with session_as(ADMINISTRATOR):
        layout = {'order':['Sales by Customer Group','Credit Exposure by Group'],'widths':{'Sales by Customer Group':2}}
        assert publish_company_layout('finance',layout)['layout']==layout
        with pytest.raises(PermissionDenied): publish_company_layout('finance', {'order':['No such report']})
        with pytest.raises(PermissionDenied): get_layout(SHARED_PREFIX+'finance')
        with pytest.raises(PermissionDenied): save_layout(SHARED_PREFIX+'finance',layout)
    with session_as(Session('nobody')):
        assert company_layout('finance')=={'layout':{'order':[],'widths':{}},'can_publish':False}
        with pytest.raises(PermissionDenied): publish_company_layout('finance',layout)
    with session_as(Session('sam',frozenset({'Sales User'}))):
        from velora.reporting.runner import can_run
        from velora.meta.registry import registry
        expect=[n for n in layout['order'] if can_run(registry.report(n))]
        assert company_layout('finance')['layout']['order']==expect
        assert get_layout('visualisation-layout:v1:finance') is None
    with session_as(Session('Guest')):
        with pytest.raises(PermissionDenied): company_layout('finance')


def test_company_dashboard_http_permissions(site):
    c=TestClient(create_app(auto_init=False))
    admin={'X-Velora-User':'boss','X-Velora-Roles':'System Manager'}
    other={'X-Velora-User':'bob'}
    url='/api/visualisation/company-layout'
    body={'module':'finance','layout':{'order':[]}}
    assert c.post(url,headers=other,json=body).status_code==403
    r=c.post(url,headers=admin,json=body);assert r.status_code==200,r.text
    assert c.get(url+'?module=finance',headers=other).json()['data']=={'layout':{'order':[],'widths':{}},'can_publish':False}
    assert c.post('/api/report-layout',headers=other,json={'key':'visualisation-company:v1:finance','layout':{}}).status_code==403


def test_bundled_builtin_apps_accept_framework_candidate():
    from velora.apps import _validate_install_requirements
    for app in ('velora_notify','velora_search'):
        _validate_install_requirements(app)
