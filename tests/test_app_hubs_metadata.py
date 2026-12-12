from types import SimpleNamespace as S
import pytest
from velora.app_hubs import validate_hubs, visible_app_hubs
from velora.exceptions import MetaError

RAW = [{"id":"ops","title":"Operations","blurb":"Daily operations","groups":[{"name":"Daily","doctypes":["Allowed","Denied","Foreign","Missing"],"reports":["Visible","Private","Foreign Report"]}]}]

def test_validation_namespace_and_defaults():
    h = validate_hubs("sample", RAW)[0]
    assert h["id"] == "ext-sample-ops" and h["new_tab"] is True

@pytest.mark.parametrize("change", [{"id":"../bad"},{"color":"red;evil"},{"new_tab":"yes"},{"icon":"bad"},{"groups":[{"name":"x","doctypes":["a"]},{"name":"x","doctypes":["a"]}]}])
def test_reject_invalid_metadata(change):
    with pytest.raises(MetaError): validate_hubs("sample", [{**RAW[0],**change}])

def test_server_filters_resources_and_ownership():
    ds = [S(name=n, app=a, istable=False, hide_from_menu=False) for n,a in [("Allowed","sample"),("Denied","sample"),("Foreign","other")]]
    rs = [S(name=n, app=a) for n,a in [("Visible","sample"),("Private","sample"),("Foreign Report","other")]]
    reg = S(all=lambda: ds,reports=lambda:rs,apps=["sample"],app_extensions=lambda:[{"name":"sample","app_hubs":validate_hubs("sample",RAW)}])
    h=visible_app_hubs(reg,lambda d:d.name != "Denied",lambda r:r.name != "Private")
    assert h[0]["groups"] == [{"name":"Daily","doctypes":["Allowed"],"reports":["Visible"]}]
    assert visible_app_hubs(reg,lambda d:False,lambda r:False)==[]
    reg.apps=[]
    assert visible_app_hubs(reg,lambda d:True,lambda r:True)==[]


def test_overview_validation_and_visibility():
    overview = [
        {"id":"count", "kind":"count", "target":"Allowed", "label":"Records"},
        {"id":"status", "kind":"status", "target":"Allowed", "label":"By status"},
        {"id":"denied", "kind":"count", "target":"Denied", "label":"Denied records"},
        {"id":"report", "kind":"report", "target":"Visible", "label":"Priority report"},
        {"id":"foreign", "kind":"report", "target":"Foreign Report", "label":"Foreign report"},
    ]
    raw = [{**RAW[0], "overview":overview}]
    ds = [S(name=n, app=a, istable=False, hide_from_menu=False, issingle=False,
            get_field=lambda f: S(fieldtype="Select")) for n,a in [("Allowed","sample"),("Denied","sample")]]
    rs = [S(name=n, app=a) for n,a in [("Visible","sample"),("Foreign Report","other")]]
    reg = S(all=lambda: ds,reports=lambda:rs,apps=["sample"],app_extensions=lambda:[{"name":"sample","app_hubs":validate_hubs("sample",raw)}])
    get = lambda: visible_app_hubs(reg,lambda d:d.name != "Denied",lambda r:True)[0]["overview"]
    assert [w["id"] for w in get()] == ["count","status","report"]
    ds[0].get_field = lambda f: S(fieldtype="Data")
    assert [w["id"] for w in get()] == ["count","report"]
    ds[0].issingle = True
    assert [w["id"] for w in get()] == ["report"]

@pytest.mark.parametrize("widgets", [
    [{"id":"count", "kind":"count", "target":"Unknown", "label":"Unknown"}],
    [{"id":"bad", "kind":"script", "target":"Allowed", "label":"Bad"}],
    [{"id":"count", "kind":"count", "target":"Allowed", "label":"Records"}]*2,
    [{"id":"count", "kind":"report", "target":"Allowed", "label":"Wrong target"}],
    [{}]*9,
])
def test_reject_invalid_overview(widgets):
    with pytest.raises(MetaError): validate_hubs("sample", [{**RAW[0],"overview":widgets}])


def test_metric_schema_and_visibility():
    m = {"id":"oil", "kind":"metric", "target":"Allowed", "label":"Oil", "operation":"sum", "field":"oil_volume", "unit":"bbl", "date_field":"day", "submitted_only":True, "filters":[["unit","=","bbl"]], "description":"Submitted barrels"}
    raw = [{**RAW[0], "overview":[m]}]
    fs = {"oil_volume":S(fieldtype="Float"), "day":S(fieldtype="Date"), "unit":S(fieldtype="Select")}
    doc = S(name="Allowed",app="sample",istable=False,hide_from_menu=False,issingle=False,is_submittable=True,get_field=fs.get)
    reg = S(all=lambda:[doc],reports=lambda:[],apps=["sample"],app_extensions=lambda:[{"name":"sample","app_hubs":validate_hubs("sample",raw)}])
    assert visible_app_hubs(reg,lambda d:True,lambda r:False)[0]["overview"][0]["field"] == "oil_volume"
    fs["oil_volume"] = S(fieldtype="Data")
    assert not visible_app_hubs(reg,lambda d:True,lambda r:False)[0]["overview"]
    assert not visible_app_hubs(reg,lambda d:False,lambda r:False)
    for change in ({"operation":"eval"},{"field":"x;DROP"},{"filters":[["docstatus","=","0"]]},{"filters":[["unit","raw SQL","bbl"]]},{"submitted_only":"yes"},{"unit":""}):
        with pytest.raises(MetaError): validate_hubs("sample",[{**raw[0],"overview":[{**m,**change}]}])


def test_count_status_widgets_exclude_cancelled_submittable_documents():
    raw=[{**RAW[0], 'overview':[{'id':k,'kind':k,'target':'Allowed','label':k} for k in ('count','status')]}]
    doc=S(name='Allowed',app='sample',istable=False,hide_from_menu=False,issingle=False,is_submittable=True,get_field=lambda f:S(fieldtype='Select'))
    reg=S(all=lambda:[doc],reports=lambda:[],apps=['sample'],app_extensions=lambda:[{'name':'sample','app_hubs':validate_hubs('sample',raw)}])
    assert all(w['exclude_cancelled'] for w in visible_app_hubs(reg,lambda d:True,lambda r:True)[0]['overview'])
    doc.is_submittable=False
    assert not any(w['exclude_cancelled'] for w in visible_app_hubs(reg,lambda d:True,lambda r:True)[0]['overview'])
