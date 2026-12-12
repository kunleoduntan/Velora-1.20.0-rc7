import pytest
from fastapi.testclient import TestClient
from velora import new_doc
from velora.api import create_app
from velora.api.search import search_link
from velora.exceptions import ValidationError, PermissionDenied
from velora.meta.registry import registry
from velora.permissions import Session, session_as
from test_row_security_v038 import _setup_role


def test_one_character_and_exact_code(site):
    new_doc('Customer Group',group_name='Retail').insert()
    d=new_doc('Customer',customer_name='Abuja Shop',customer_group='Retail').insert()
    assert any(x['name']==d.name for x in search_link('Customer','a'))
    assert search_link('Customer',d.name,limit=1)[0]['name']==d.name


def test_malformed_filters_fail_closed(site):
    with pytest.raises(ValidationError):search_link('Customer','a',{'unknown':1})
    with pytest.raises(ValidationError):search_link('Customer','a',[['_any','like',['%', ['name']]]])
    c=TestClient(create_app(auto_init=False))
    r=c.get('/api/search-link',params={'doctype':'Customer','txt':'a','filters':'not-json'},headers={'X-Velora-User':'Administrator','X-Velora-Roles':'System Manager'})
    assert r.status_code>=400


def test_link_results_respect_row_scope(site):
    _setup_role()
    roles=frozenset({'Sales Scoped'})
    with session_as(Session('alice@example.com',roles)):
        a=new_doc('Customer',customer_name='Zulu Alice').insert()
    with session_as(Session('bob@example.com',roles)):
        new_doc('Customer',customer_name='Zulu Bob').insert()
    with session_as(Session('alice@example.com',roles)):
        assert [x['name'] for x in search_link('Customer','zulu')]==[a.name]


def test_fallback_title_respects_field_permission(site,monkeypatch):
    new_doc('Customer Group',group_name='Retail').insert()
    d=new_doc('Customer',customer_name='Confidential Name',customer_group='Retail').insert()
    import velora.api.search as search
    meta=registry.get('Customer'); original=meta.title_field
    try:
        meta.title_field=None
        original_access=search.field_access
        monkeypatch.setattr(search,'field_access',lambda dt,f: 'hidden' if f=='customer_name' else original_access(dt,f))
        rows=search_link('Customer',d.name)
        assert rows and 'Confidential Name' not in str(rows)
    finally:meta.title_field=original
