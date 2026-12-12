import pytest
from velora.reporting.definition import ReportDef
from velora.reporting.runner import normalize_filters
from velora.exceptions import ValidationError
from velora.api.finance_requests import _policy


def test_multilink_validates_array_and_deduplicates():
    rd=ReportDef.from_dict({'name':'Account Selection','type':'script','filters':[{'fieldname':'accounts','fieldtype':'MultiLink','options':'Account'}]})
    assert normalize_filters(rd, {'accounts':['A','B','A']}) == {'accounts':['A','B']}
    assert normalize_filters(rd, {'accounts':[]}) == {}
    for v in ('A,B',[{}],[''],['A']*201):
        with pytest.raises(ValidationError): normalize_filters(rd,{'accounts':v})


def test_finance_request_policy_uses_active_database(monkeypatch):
    def fake(doctype, **kwargs):
        assert doctype == 'Finance Request Policy'
        assert 'company' not in kwargs['fields']
        return [{'name':'Standard','finance_roles':['Finance Manager'],'manager_roles':'["Finance Manager"]'}]
    monkeypatch.setattr('velora.get_list',fake)
    assert _policy()['manager_roles']==['Finance Manager']
    assert _policy()['finance_roles']==['Finance Manager']
    monkeypatch.setattr('velora.get_list',lambda *args,**kwargs:[])
    with pytest.raises(ValidationError): _policy()
