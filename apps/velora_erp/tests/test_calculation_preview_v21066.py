from decimal import Decimal
from types import SimpleNamespace as NS
import pytest
from velora.exceptions import ValidationError, PermissionDenied
from velora_erp.finance import calculation_preview as p


def test_employee_loan_schedule_matches_engine():
    b=dict(principal_amount='1200',annual_interest_rate=12,term_months=12,loan_date='2026-12-01',first_repayment_date='2027-01-31',repayment_method='Equal Instalment')
    result=p.employee_loan(b)
    assert result['schedule'][-1]['closing_balance']==0
    assert result['schedule'][1]['due_date']=='2027-02-28'
    assert result['total_repayment']==Decimal(1200)+result['total_interest']
    with pytest.raises(ValidationError): p.employee_loan({**b,'term_months':601})
    with pytest.raises(ValidationError): p.employee_loan({**b,'annual_interest_rate':'NaN'})


def test_permission_gate(monkeypatch):
    monkeypatch.setattr(p,'registry',NS(get=lambda x:x))
    def deny(*args): raise PermissionDenied('denied')
    monkeypatch.setattr(p,'check_permission',deny)
    with pytest.raises(PermissionDenied): p.preview('employee-loan',{})
    monkeypatch.setattr(p,'field_access',lambda *args:'hidden')
    with pytest.raises(PermissionDenied): p.visible('Salary Structure',['earnings'])


def test_financing_fixed_and_floating(monkeypatch):
    f=NS(docstatus=1,status='Active',interest_rate_type='Fixed',start_date='2026-01-01',expiry_date='2027-12-31',interest_rate=12,default_tenor_months=12,grace_period_months=0,repayment_structure='Equal principal',repayment_frequency='Monthly',day_count_basis='Actual/365')
    monkeypatch.setattr(p,'read',lambda *a:f)
    b=dict(facility='FAC-1',drawdown_date='2026-12-01',amount=1200)
    result=p.financing(b)
    assert len(result['schedule'])==12 and result['schedule'][-1]['closing_principal']==0
    assert sum(x['principal_due'] for x in result['schedule'])==1200
    f.interest_rate_type='Floating'
    monkeypatch.setattr(p,'visible_rate_history',lambda facility,start,rate:[(start,rate),(p.day('2027-01-01'),Decimal(24))])
    floating=p.financing(b)
    assert floating['rate_type']=='Floating' and floating['total_interest']>result['total_interest']


def test_basic_salary_and_unsupported_tax(monkeypatch):
    a=NS(component_code='BASIC',component_type='Earning',calculation_type='Fixed',amount=1000,condition=None,prorate_by_attendance=False)
    b=NS(component_code='DED',component_type='Deduction',calculation_type='Percentage of Base',rate=10,condition=None,prorate_by_attendance=False)
    s=NS(docstatus=1,disabled=0,components=[a,b]);monkeypatch.setattr(p,'read',lambda *a:s);monkeypatch.setattr(p,'visible',lambda *a:None)
    r=p.salary(dict(salary_structure='S',base_salary=1000));assert r['net_pay']==900
    b.calculation_type='Progressive Tax'
    with pytest.raises(ValidationError,match='Payroll Run'):p.salary(dict(salary_structure='S',base_salary=1000))


def test_landed_cost_source_quantities_and_exact_remainder(monkeypatch):
    receipt=NS(docstatus=1,warehouse='WH',exchange_rate=1,lines=[NS(name='A',item_code='I',quantity=2,conversion_factor=5,valuation_rate=20),NS(name='B',item_code='J',quantity=1,conversion_factor=2,valuation_rate=10)])
    monkeypatch.setattr(p,'read',lambda *a:receipt);monkeypatch.setattr(p,'visible',lambda *a:None)
    b=dict(purchase_receipt='R',charges=[{'amount':'100.01'}],allocations=[{'source_line':'A','quantity':999},{'source_line':'B'}],allocation_method='By Quantity')
    r=p.landed_cost(b);assert r['rows'][0]['quantity']==10 and r['rows'][1]['quantity']==2
    assert r['allocated_total']==Decimal('100.01') and r['rows'][0]['allocated_amount']==Decimal('83.34')
    with pytest.raises(ValidationError):p.landed_cost({**b,'allocations':[{'source_line':'A'},{'source_line':'A'}]})


def test_depreciation_financial_book(monkeypatch):
    book=NS(disabled=0,book_type='Financial');asset=NS(name='A',status='Active',components=[],asset_category='C',depreciation_method='Straight Line',residual_value=0,carrying_amount=1200,useful_life_months=12,depreciation_start_date='2026-01-01',last_depreciation_date=None,acquisition_date='2026-01-01');cat=NS(default_depreciation_method='Straight Line')
    monkeypatch.setattr(p,'read',lambda dt,*a:{'Fixed Asset':asset,'Fixed Asset Category':cat,'Fixed Asset Depreciation Book':book}[dt])
    monkeypatch.setattr(p,'visible',lambda *a:None)
    b=dict(depreciation_book='F',period_start='2026-01-01',period_end='2026-01-31',posting_date='2026-01-31',lines=[{'asset':'A'}])
    r=p.depreciation(b);assert r['total_depreciation']==Decimal('101.85')
    asset.components=[NS(status='Disposed')]
    with pytest.raises(ValidationError):p.depreciation(b)


def test_actual_sqlite_facility_preview_does_not_create_drawdown(tmp_path):
    import velora
    from velora import get_list
    from test_treasury import _world
    from datetime import date
    a=_world(tmp_path)
    try:
        before=get_list('Financing Drawdown',fields=['name'],ignore_permissions=True)
        result=p.preview('financing',{'facility':a['fac'].name,'drawdown_date':date.today().isoformat(),'amount':1200})
        assert len(result['schedule'])==12 and result['schedule'][-1]['closing_principal']==0
        assert get_list('Financing Drawdown',fields=['name'],ignore_permissions=True)==before
        r=p.preview('employee-loan',dict(principal_amount=1200,annual_interest_rate=0,term_months=12,loan_date='2026-12-01',first_repayment_date='2027-01-31',repayment_method='Equal Principal'))
        assert r['total_repayment']==1200
        from velora.permissions import Session, session_as
        with session_as(Session('no-access@example.test',frozenset())):
            with pytest.raises(PermissionDenied): p.preview('financing',{'facility':a['fac'].name,'drawdown_date':date.today().isoformat(),'amount':1200})
    finally:velora.shutdown()


def test_salary_structure_formula_condition_and_missing_context(monkeypatch):
    a=NS(component_code='BASIC',component_type='Earning',calculation_type='Fixed',amount=1000,sequence=1,condition=None,prorate_by_attendance=False)
    b=NS(component_code='BONUS',component_type='Earning',calculation_type='Formula',formula='BASIC * 0.1',sequence=2,condition='base_salary >= 1000',prorate_by_attendance=False)
    s=NS(docstatus=1,disabled=0,components=[a,b]);monkeypatch.setattr(p,'read',lambda *a:s);monkeypatch.setattr(p,'visible',lambda *a:None)
    assert p.salary(dict(salary_structure='S',base_salary=1000))['gross_earnings']==1100
    assert p.salary(dict(salary_structure='S',base_salary=900))['gross_earnings']==1000
    b.formula='overtime_hours * 100'
    with pytest.raises(ValidationError,match='full Payroll Run context'):p.salary(dict(salary_structure='S',base_salary=1000))


def test_financing_zero_rate_override(monkeypatch):
    f=NS(docstatus=1,status='Active',interest_rate_type='Fixed',start_date='2026-01-01',expiry_date='2027-12-31',interest_rate=12,default_tenor_months=12,grace_period_months=2,repayment_structure='Equal principal',repayment_frequency='Monthly',day_count_basis='Actual/365')
    monkeypatch.setattr(p,'read',lambda *a:f)
    r=p.financing(dict(facility='F',drawdown_date='2026-12-01',amount=1200,interest_rate=0,grace_period_months=0))
    assert r['total_interest']==0 and r['schedule'][0]['principal_due']>0


def test_floating_history_requires_complete_readable_rows(monkeypatch):
    monkeypatch.setattr(p,'visible',lambda *a:None)
    monkeypatch.setattr(p,'get_list',lambda *a,**k:[{'effective_date':'2027-01-01','new_interest_rate':24}])
    monkeypatch.setattr(p,'get_count',lambda *a,**k:2)
    with pytest.raises(PermissionDenied):p.visible_rate_history('F',p.day('2026-12-01'),Decimal(12))
    monkeypatch.setattr(p,'get_count',lambda *a,**k:1)
    assert p.visible_rate_history('F',p.day('2026-12-01'),Decimal(12))[-1][1]==24


def test_drawdown_save_matches_zero_rate_and_grace_preview(tmp_path):
    import velora
    from velora import new_doc
    from test_treasury import _world, MAKER, session_as
    from datetime import date
    a=_world(tmp_path,grace_period_months=2)
    try:
        body=dict(facility=a['fac'].name,drawdown_date=date.today().isoformat(),amount=1200,interest_rate=0,grace_period_months=0)
        expected=p.preview('financing',body)
        with session_as(MAKER):
            d=new_doc('Financing Drawdown',**body,bank_account=a['bank'].name,narration='zero rate test').insert()
        assert d.interest_rate==0 and d.grace_period_months==0
        assert [Decimal(str(x.total_due)) for x in d.schedule]==[x['total_due'] for x in expected['schedule']]
    finally:velora.shutdown()


def test_floating_preview_matches_saved_schedule_with_recorded_rate_change(tmp_path):
    import velora
    from velora import new_doc, get_list
    from test_treasury import _world, MAKER, session_as, approve_submit
    from datetime import date, timedelta
    a=_world(tmp_path,interest_rate_type='Floating',reference_rate_name='MPR',rate_spread=2)
    try:
        with session_as(MAKER):
            amend=new_doc('Facility Amendment',facility=a['fac'].name,effective_date=date.today()-timedelta(days=5),reason='rate update',new_interest_rate=25).insert()
        approve_submit(amend)
        body=dict(facility=a['fac'].name,drawdown_date=(date.today()-timedelta(days=40)).isoformat(),amount=1200,interest_rate=20)
        before=get_list('Financing Drawdown',fields=['name'],ignore_permissions=True)
        result=p.preview('financing',body)
        assert get_list('Financing Drawdown',fields=['name'],ignore_permissions=True)==before
        assert result['rate_type']=='Floating'
        with session_as(MAKER):
            d=new_doc('Financing Drawdown',**body,bank_account=a['bank'].name,narration='floating preview test').insert()
        assert [Decimal(str(x.total_due)) for x in d.schedule]==[x['total_due'] for x in result['schedule']]
    finally:velora.shutdown()
