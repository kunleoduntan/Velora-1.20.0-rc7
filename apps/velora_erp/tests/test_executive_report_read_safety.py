"""Executive report source reads must use native permissions and respect the 1,000-row ceiling."""
import pytest
from velora_erp.administration import insight
from velora_erp.hr import report_support


def test_decision_read_paginates_without_permission_override(monkeypatch):
    calls = []
    def read(dt, **kw):
        calls.append(kw)
        assert not kw.get('ignore_permissions')
        assert kw['order_by'] == 'name asc'
        return [{'name': str(i), 'customer_name': str(i)} for i in range(kw['offset'], min(2101, kw['offset'] + kw['limit']))]
    monkeypatch.setattr(insight, 'get_list', read)
    assert len(insight.names('Customer', 'customer_name')) == 2101
    assert [c['offset'] for c in calls] == [0, 1000, 2000]


def test_invoice_read_denial_propagates(monkeypatch):
    from velora.exceptions import PermissionDenied
    def read(dt, **kw):
        assert not kw.get('ignore_permissions')
        raise PermissionDenied('not allowed')
    monkeypatch.setattr(insight, 'get_list', read)
    with pytest.raises(PermissionDenied):
        insight.invoices('Sales Invoice')


@pytest.mark.parametrize('size',[0,1000,1001,5000,5001])
def test_hr_read_page_ceiling_and_explicit_cap(monkeypatch,size):
    from types import SimpleNamespace
    monkeypatch.setattr(report_support,'registry',SimpleNamespace(get=lambda dt:dt))
    monkeypatch.setattr(report_support,'check_permission',lambda meta,action:None)
    calls=[]
    def read(dt, **kw):
        calls.append(kw)
        assert kw['limit']<=1000 and not kw.get('ignore_permissions')
        return [{'name':str(i)} for i in range(kw['offset'],min(size,kw['offset']+kw['limit']))]
    monkeypatch.setattr(report_support,'get_list',read)
    if size>5000:
        with pytest.raises(Exception,match='More than 5,000'):
            report_support.read('Employee',['name'])
    else:
        rows=report_support.read('Employee',['name'])
        assert len(rows)==size
        assert len({r['name'] for r in rows})==size


def test_raw_financial_aggregate_rejects_row_restricted_access(monkeypatch):
    import velora
    from types import SimpleNamespace
    from velora.exceptions import PermissionDenied
    from velora_erp.finance import reporting_provider as provider
    monkeypatch.setattr(velora, 'registry', SimpleNamespace(get=lambda dt:dt))
    monkeypatch.setattr(provider, 'check_permission',lambda meta,action:None)
    monkeypatch.setattr(provider,'get_table',lambda dt:dt)
    monkeypatch.setattr(provider,'row_policy_sql',lambda dt,action,t: object() if dt=='Account Ledger Record' else None)
    with pytest.raises(PermissionDenied,match='unrestricted row access'):
        provider.check_access()


def test_sales_margin_denies_hidden_child_cost_field(monkeypatch):
    from velora.exceptions import PermissionDenied
    from velora_erp.finance.inventory import report_rows
    import velora.permissions
    monkeypatch.setattr(velora.permissions,'field_access',lambda dt,f: 'hidden' if f=='cost_rate' else 'editable')
    with pytest.raises(PermissionDenied,match='table fields are not readable'):
        report_rows.require_child_fields('Sales Invoice','lines','Sales Invoice Line',['item_code','cost_rate'])
