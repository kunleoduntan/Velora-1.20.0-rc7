import pytest
import velora
from velora import new_doc, get_doc, get_list, Session, session_as
from velora.exceptions import ValidationError
from velora.meta.registry import registry

@pytest.fixture(scope='module', autouse=True)
def site(tmp_path_factory):
    velora.configure(db_url=f"sqlite:///{tmp_path_factory.mktemp('gov') / 'gov.db'}", apps=['velora_notify','velora_search','velora_erp','velora_projectone','velora_governmentone'], developer_mode=True)
    velora.init(); velora.migrate()
    yield
    velora.shutdown()

@pytest.fixture(autouse=True)
def admin(site):
    with session_as(Session('Administrator',frozenset({'System Manager'}))):
        yield

def test_metadata():
    mine=[d for d in registry.all() if d.app=='velora_governmentone']
    assert len(mine)==29
    assert all(not d.get_field('company') for d in mine)
    for d in mine:
        if not d.istable: assert registry.controller_for(d.name)

def test_procurement():
    doc=new_doc('Procurement Method',method_name='Competitive',minimum_bids=3).insert()
    assert get_doc('Procurement Method',doc.name).minimum_bids==3
    with pytest.raises(ValidationError): new_doc('Procurement Method',method_name='Invalid',minimum_bids=-1).insert()

def test_phasing():
    values={f'month_{i}':0 for i in range(1,13)}; values.update(month_1=40,month_2=60)
    d=new_doc('Revenue Phasing',phasing_name='Seasonal',**values).insert()
    assert get_doc('Revenue Phasing',d.name).total_percent==100
    values['month_1']=41
    with pytest.raises(ValidationError): new_doc('Revenue Phasing',phasing_name='Invalid',**values).insert()

def test_hierarchy():
    a=new_doc('Fund',fund_name='Main',fund_code='MAIN',fund_type='Other',is_group=1).insert()
    b=new_doc('Fund',fund_name='Restricted',fund_code='SUB',fund_type='Other',parent_fund=a.name,restricted=1).insert()
    with pytest.raises(ValidationError): new_doc('Fund',fund_name='Bad',fund_code='BAD',fund_type='Other',parent_fund=b.name).insert()
    b.is_group=1;b.save();a.parent_fund=b.name
    with pytest.raises(ValidationError): a.save()

def test_geography():
    with pytest.raises(ValidationError): new_doc('Geographic Area',area_name='Bad',area_code='BAD',area_type='Country',latitude=91).insert()

def test_classification():
    with pytest.raises(ValidationError): new_doc('Classification',classification_name='Bad',classification_code='BAD',classification_type='IPSAS Account Class').insert()

def test_guest_no_read():
    from velora.permissions import has_permission
    with session_as(Session('guest',frozenset({'Guest'}))):
        assert not has_permission(registry.get('Fund'),'read')

def test_government_and_mda():
    if not get_list('Currency',filters={'name':'NGN'},fields=['name']):
        new_doc('Currency',currency_code='NGN',currency_name='Naira').insert()
    g=new_doc('Government',government_name='Example State',government_code=' ex ',tier='State',country='Nigeria',currency='NGN').insert()
    assert g.name=='EX'
    m=new_doc('MDA',mda_name='Education',mda_code='EDU',government=g.name,is_group=1).insert()
    new_doc('MDA',mda_name='Schools',mda_code='SCH',government=g.name,parent_mda=m.name).insert()
    m.is_group=0
    with pytest.raises(ValidationError): m.save()

def test_native_hub():
    from velora.app_hubs import visible_app_hubs
    from velora.permissions import has_permission
    hubs=visible_app_hubs(registry,lambda d:has_permission(d,'read'),lambda r:False)
    hub=next(h for h in hubs if h['app']=='velora_governmentone')
    assert sum(len(g['doctypes']) for g in hub['groups'])==24
    with session_as(Session('guest',frozenset({'Guest'}))):
        assert not any(h['app']=='velora_governmentone' for h in visible_app_hubs(registry,lambda d:has_permission(d,'read'),lambda r:False))

@pytest.fixture(scope='module')
def budget_refs(site):
    with session_as(Session('Administrator',frozenset({'System Manager'}))):
        if not get_list('Currency',filters={'name':'NGN'},fields=['name']):
            new_doc('Currency',currency_code='NGN',currency_name='Naira').insert()
        g=new_doc('Government',government_name='Budget State',government_code='BUD',tier='State',country='Nigeria',currency='NGN').insert()
        m=new_doc('MDA',mda_name='Budget Office',mda_code='BUDOFF',government=g.name).insert()
        y=new_doc('Financial Year',year_name='FY2090',start_date='2090-01-01',end_date='2090-12-31').insert()
        group=new_doc('Account Group',group_code='GOVX',group_name='Budget expense',root_type='Expense').insert()
        kind=new_doc('Account Type',type_code='GOVEXP',type_name='Budget expense',root_type='Expense',normal_balance='Debit').insert()
        a=new_doc('Account',account_code='82990',account_name='Budget travel',account_group=group.name,account_type=kind.name).insert()
        c=new_doc('Budget Call',title='2090 call',fiscal_year=y.name,issued_on='2089-09-01',submission_deadline='2089-10-01').insert().submit()
        return dict(fiscal_year=y.name,mda=m.name,budget_call=c.name),a.name

def test_budget_call_dates(budget_refs):
    refs,_=budget_refs
    with pytest.raises(ValidationError): new_doc('Budget Call',title='Bad call',fiscal_year=refs['fiscal_year'],issued_on='2089-10-01',submission_deadline='2089-09-01').insert()

def test_proposal_persistence_and_block(budget_refs):
    refs,a=budget_refs
    d=new_doc('MDA Budget',budget_type='Original',**refs)
    d.append('lines',{'account':a,'amount':1250.25})
    d.insert()
    assert float(get_doc('MDA Budget',d.name).total_amount)==1250.25
    with pytest.raises(ValidationError): d.submit()
    assert get_doc('MDA Budget',d.name).docstatus==0

def test_duplicate_and_negative_budget(budget_refs):
    refs,a=budget_refs
    for vals in [(100,100),(-100,)]:
        d=new_doc('MDA Budget',budget_type='Original',**refs)
        for v in vals: d.append('lines',{'account':a,'amount':v})
        with pytest.raises(ValidationError): d.insert()

def test_ceiling_draft_and_block(budget_refs):
    refs,_=budget_refs
    d=new_doc('Budget Ceiling',ceiling_type='Personnel',amount=10000,**refs).insert()
    with pytest.raises(ValidationError): d.submit()
    assert get_doc('Budget Ceiling',d.name).docstatus==0

def test_call_cancel_dependency(budget_refs):
    refs,_=budget_refs
    new_doc('Budget Ceiling',ceiling_type='Total',amount=100,**refs).insert()
    with pytest.raises(ValidationError): get_doc('Budget Call',refs['budget_call']).cancel()

def test_appropriation_draft(budget_refs):
    refs,a=budget_refs
    b=new_doc('MDA Budget',budget_type='Original',**refs); b.append('lines',{'account':a,'amount':100}); b.insert()
    d=new_doc('Appropriation',title='Draft act',fiscal_year=refs['fiscal_year'],appropriation_type='Original',approval_date='2089-12-01')
    d.append('budgets',{'mda_budget':b.name}); d.insert()
    assert float(get_doc('Appropriation',d.name).total_amount)==100
    with pytest.raises(ValidationError): d.submit()
    assert get_doc('Appropriation',d.name).docstatus==0
    d.append('budgets',{'mda_budget':b.name})
    with pytest.raises(ValidationError): d.save()

def test_revision_draft(budget_refs):
    refs,a=budget_refs
    d=new_doc('Budget Revision',fiscal_year=refs['fiscal_year'],posting_date='2090-02-01',revision_type='Virement',reason='Test')
    d.append('lines',{'mda':refs['mda'],'account':a,'amount_change':100})
    with pytest.raises(ValidationError): d.insert()
    d.revision_type='Increase'; d.insert(); assert float(d.total_change)==100
    with pytest.raises(ValidationError): d.submit()

def test_release_draft(budget_refs):
    refs,a=budget_refs
    d=new_doc('Budget Release',fiscal_year=refs['fiscal_year'],release_date='2090-02-01',release_channel='Spending Authority',release_type='Warrant')
    d.append('lines',{'mda':refs['mda'],'account':a,'amount':50}); d.insert(); assert float(d.total_amount)==50
    with pytest.raises(ValidationError): d.submit()
    d.release_date='2091-01-01'
    with pytest.raises(ValidationError): d.save()

def test_commitment_draft(budget_refs):
    refs,a=budget_refs
    d=new_doc('Commitment',fiscal_year=refs['fiscal_year'],commitment_date='2090-03-01',mda=refs['mda'],account=a,amount=40,description='Draft commitment').insert()
    assert float(d.amount)==40
    with pytest.raises(ValidationError): d.submit()
    assert get_doc('Commitment',d.name).docstatus==0

def test_planning_ceiling_lifecycle(budget_refs):
    refs,a=budget_refs
    ceiling=new_doc('Budget Ceiling',ceiling_type='Total',amount=100,**refs).insert().submit()
    with pytest.raises(ValidationError):
        new_doc('Budget Ceiling',ceiling_type='Total',amount=200,**refs).insert().submit()
    def proposal(value,kind='Original'):
        d=new_doc('MDA Budget',budget_type=kind,**refs)
        d.append('lines',{'account':a,'amount':value})
        return d.insert()
    with pytest.raises(ValidationError): proposal(10,'Supplementary').submit()
    original=proposal(60).submit()
    with pytest.raises(ValidationError): proposal(1).submit()
    with pytest.raises(ValidationError): proposal(41,'Supplementary').submit()
    extra=proposal(40,'Supplementary').submit()
    with pytest.raises(ValidationError): ceiling.cancel()
    with pytest.raises(ValidationError): original.cancel()
    extra.cancel(); original.cancel(); ceiling.cancel()
    assert get_doc('Budget Ceiling',ceiling.name).docstatus==2

def test_authority_lifecycle(budget_refs):
    from decimal import Decimal as D
    from velora_governmentone.ledger import position_map, lock_year
    from velora.db import transaction
    refs,a=budget_refs
    year=refs['fiscal_year']; mda=refs['mda']; k=(mda,'','',a)
    ceiling=new_doc('Budget Ceiling',ceiling_type='Total',amount=100,**refs).insert().submit()
    b=new_doc('MDA Budget',budget_type='Original',**refs); b.append('lines',{'account':a,'amount':100}); b.insert().submit()
    def appropriation():
        d=new_doc('Appropriation',title='Act',fiscal_year=year,appropriation_type='Original',approval_date='2089-12-01',approved_by='Assembly',approval_reference='ACT-1'); d.append('budgets',{'mda_budget':b.name}); return d.insert()
    def pos():
        with transaction():
            lock_year(year); return position_map(year).get(k)
    app=appropriation().submit(); assert pos().appropriation==D('100')
    with pytest.raises(ValidationError): appropriation().submit()
    with pytest.raises(ValidationError): b.cancel()
    def revision(v):
        d=new_doc('Budget Revision',fiscal_year=year,posting_date='2090-01-01',revision_type='Reduction',reason='Test',approval_reference='REV-1'); d.append('lines',{'mda':mda,'account':a,'amount_change':v}); return d.insert()
    with pytest.raises(ValidationError): revision(-101).submit()
    r=revision(-20).submit(); assert pos().appropriation==D('80')
    def release(v,channel='Spending Authority'):
        d=new_doc('Budget Release',fiscal_year=year,release_date='2090-02-01',release_channel=channel,release_type='Warrant',issuing_authority='Treasury',reference='WARRANT-1'); d.append('lines',{'mda':mda,'account':a,'amount':v}); return d.insert()
    with pytest.raises(ValidationError): release(81).submit()
    auth=release(60).submit(); cash=release(50,'Cash').submit()
    assert (pos().appropriation,pos().authority,pos().cash)==(D('80'),D('60'),D('50'))
    with pytest.raises(ValidationError): release(21).submit()
    def commitment(v,date='2090-03-01'):
        return new_doc('Commitment',fiscal_year=year,commitment_date=date,mda=mda,account=a,amount=v,description='Verified planned purchase').insert()
    c=commitment(40).submit(); assert pos().committed==D('40') and pos().available==D('20')
    with pytest.raises(ValidationError): commitment(21).submit()
    with pytest.raises(ValidationError): commitment(1,'2090-01-01').submit()
    with pytest.raises(ValidationError): auth.cancel()
    later=release(1).submit(); assert pos().authority==D(61); later.cancel()
    def release_commitment(v,date='2090-03-02'):
        return new_doc('Commitment Release',fiscal_year=year,commitment=c.name,release_date=date,amount=v,reason='Scope reduced').insert()
    rel=release_commitment(15).submit(); assert pos().committed==D('25')
    with pytest.raises(ValidationError): release_commitment(26).submit()
    with pytest.raises(ValidationError): release_commitment(1,'2090-02-01')
    with pytest.raises(ValidationError): c.cancel()
    c2=commitment(30,'2090-03-03').submit(); assert pos().committed==D('55')
    with pytest.raises(ValidationError): rel.cancel()
    c2.cancel()
    def obligation(v,ref='CERT-1',date='2090-03-04'):
        return new_doc('Budget Obligation',fiscal_year=year,commitment=c.name,obligation_date=date,amount=v,reason='Certified work',evidence_reference=ref).insert()
    ob=obligation(20).submit()
    assert (pos().committed,pos().obligated,pos().consumed,pos().available)==(D('5'),D('20'),D('25'),D('35'))
    with pytest.raises(ValidationError): obligation(6,'CERT-2').submit()
    with pytest.raises(ValidationError): obligation(1,' cert-1 ').submit()
    with pytest.raises(ValidationError): release_commitment(6,'2090-03-05').submit()
    with pytest.raises(ValidationError): c.cancel()
    ob2=obligation(5,'CERT-2').submit()
    assert pos().committed==0 and pos().obligated==25
    from velora.reporting.runner import run_report
    report=run_report('Government Budget Position',{'fiscal_year':year,'mda':mda})
    assert report.rows[0].values['obligated']==D('25')
    assert report.rows[0].values['committed']==D('0')
    detail=run_report('Government Commitment Balance',{'fiscal_year':year,'mda':mda})
    assert detail.rows[0].values['original']==D('40')
    assert detail.rows[0].values['released']==D('15')
    assert detail.rows[0].values['obligated']==D('25')
    assert detail.rows[0].values['outstanding']==D('0')
    from velora.exceptions import PermissionDenied
    with session_as(Session('other',frozenset({'System Manager'}))):
        with pytest.raises(PermissionDenied): run_report('Government Budget Position',{'fiscal_year':year})
        with pytest.raises(PermissionDenied): run_report('Government Commitment Balance',{'fiscal_year':year})
    ob2.cancel(); ob.cancel(); assert pos().committed==25 and pos().obligated==0
    assert run_report('Government Budget Position',{'fiscal_year':year}).rows[0].values['obligated']==0
    assert run_report('Government Commitment Balance',{'fiscal_year':year}).rows[0].values['outstanding']==D('25')
    rel.cancel(); c.cancel(); assert pos().committed==D('0') and pos().available==D('60')
    assert not run_report('Government Commitment Balance',{'fiscal_year':year}).rows
    with pytest.raises(ValidationError): r.cancel()
    with pytest.raises(ValidationError): app.cancel()
    cash.cancel(); auth.cancel(); r.cancel(); assert pos().appropriation==D('100')
    app.cancel(); assert pos() is None
    b.cancel(); ceiling.cancel()


def test_revenue_estimate_draft(budget_refs):
    refs,_=budget_refs
    group=new_doc('Account Group',group_code='GOVIN',group_name='Revenue',root_type='Income').insert()
    kind=new_doc('Account Type',type_code='GOVINC',type_name='Revenue',root_type='Income',normal_balance='Credit').insert()
    a=new_doc('Account',account_code='42991',account_name='Revenue estimate',account_group=group.name,account_type=kind.name).insert()
    profile=new_doc('Revenue Phasing',phasing_name='Revenue test',**{f'month_{i}':100 if i==1 else 0 for i in range(1,13)}).insert()
    d=new_doc('Revenue Estimate',title='Draft estimate',fiscal_year=refs['fiscal_year'],mda=refs['mda'],estimate_type='Original')
    d.append('lines',{'account':a.name,'phasing':profile.name,'amount':100.01})
    d.insert(); assert float(get_doc('Revenue Estimate',d.name).total_amount)==100.01
    with pytest.raises(ValidationError): d.submit()
    assert get_doc('Revenue Estimate',d.name).docstatus==0

    # Documented approval; snapshot persists, even if the profile later changes.
    d=get_doc('Revenue Estimate',d.name); d.approval_reference='AUTH-1'; d.save(); d.submit()
    from velora.reporting.runner import run_report
    report=run_report('Government Revenue Plan',{'fiscal_year':refs['fiscal_year'],'mda':refs['mda']})
    assert float(report.rows[0].values['annual'])==100.01
    assert float(report.rows[0].values['month_1'])==100.01
    profile.month_1=0; profile.month_2=100; profile.save()
    assert float(run_report('Government Revenue Plan',{'fiscal_year':refs['fiscal_year']}).rows[0].values['month_1'])==100.01
    rev=new_doc('Revenue Estimate',title='Reduction',fiscal_year=refs['fiscal_year'],mda=refs['mda'],estimate_type='Revised',approval_reference='AUTH-2')
    rev.append('lines',{'account':a.name,'phasing':profile.name,'amount':-20})
    rev.insert().submit()
    result=run_report('Government Revenue Plan',{'fiscal_year':refs['fiscal_year']}).rows[0].values
    assert float(result['annual'])==80.01 and float(result['month_2'])==-20
    with pytest.raises(ValidationError): d.cancel()
    rev.cancel(); d.reload(); d.cancel()
    assert not run_report('Government Revenue Plan',{'fiscal_year':refs['fiscal_year']}).rows
