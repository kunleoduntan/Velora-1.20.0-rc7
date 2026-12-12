import pytest
import velora
from velora import new_doc,get_doc,Session,session_as
from velora.exceptions import ValidationError
from velora.meta.registry import registry
from velora.reporting.runner import run_report
from velora.reporting.excel import report_to_xlsx
from velora.permissions import has_permission

@pytest.fixture(scope='module',params=['standalone','erp','estate','erp_estate','integrated'])
def site(tmp_path_factory,request):
    apps=['velora_notify','velora_search']
    if 'erp' in request.param: apps+=['velora_erp','velora_projectone']
    if 'estate' in request.param: apps+=['nexestate']
    if request.param=='integrated': apps+=['velora_erp','velora_projectone','nexestate','pmsone','carematrix','energyone','velora_admin','velora_governance','velora_governmentone']
    velora.configure(db_url=f"sqlite:///{tmp_path_factory.mktemp('ns')/'ns.db'}",apps=apps+['velora_nexsure'],developer_mode=True)
    velora.init();velora.migrate()
    yield
    velora.shutdown()

@pytest.fixture(autouse=True)
def admin(site):
    with session_as(Session('Administrator',frozenset({'System Manager'}))):yield

def product(code,**kw):
    fields=dict(product_name='Example motor',product_code=code,product_type='Motor',class_of_business='General',currency='NGN',coverages=[dict(coverage_name='Collision',base_premium_rate=3)])
    fields.update(kw)
    return new_doc('Underwriting Product',**fields).insert()

def test_registry():
    docs=[d for d in registry.all() if d.app=='velora_nexsure']
    assert len(docs)==66
    assert sum(d.istable for d in docs)==15
    assert all(not d.get_field('company') for d in docs)
    assert not registry.exists('Policy Contract Policy')

def test_product_rating_report():
    p=product('MOTOR1')
    assert p.name.startswith('NS-PROD-')
    assert not get_doc(p.doctype,p.name).is_active
    t=new_doc('Premium Rating Table',table_name='Motor',insurance_product=p.name,factors=[dict(factor_name='Age',factor_value='Adult',rate_adjustment_type='Discount',rate_adjustment_percent=10)]).insert()
    p.rating_table=t.name;p.save()
    with pytest.raises(ValidationError):product('MOTOR2',rating_table=t.name)
    result=run_report('Underwriting Product Configuration Summary')
    assert result.rows and report_to_xlsx(result)[:2]==b'PK'

def test_invalid():
    with pytest.raises(ValidationError):product('BAD1',currency='naira')
    with pytest.raises(ValidationError):product('BAD2',is_active=1)
    with pytest.raises(ValidationError):product('BAD3',coverages=[dict(coverage_name='X',base_premium_rate=-1)])
    with pytest.raises(ValidationError):product('BAD4',coverages=[dict(coverage_name='X',base_premium_rate=1),dict(coverage_name='x',base_premium_rate=2)])
    p=product('MOTOR3')
    with pytest.raises(ValidationError):new_doc('Premium Rating Table',table_name='Invalid',insurance_product=p.name,factors=[dict(factor_name='Age',factor_value='Adult',rate_adjustment_type='Discount',rate_adjustment_percent=101)]).insert()

def test_permissions():
    with session_as(Session('guest',frozenset({'Guest'}))):
        assert not has_permission(registry.get('Underwriting Product'),'read')

def test_profile():
    p=new_doc('Insurer Profile',profile_name='QA Profile',business_type='General Insurance',licence_reference='QA-ONLY').insert()
    assert get_doc(p.doctype,p.name).business_type=='General Insurance'
    with pytest.raises(ValidationError):new_doc('Insurer Profile',profile_name='Broker',business_type='Insurance Broking',licence_reference='QA').insert()

def test_quotation_underwriting():
    p=product('WAVE2')
    c=new_doc('Class of Business',class_name='Motor',class_code='General',business_type='General Insurance').insert()
    profile=get_doc('Insurer Profile','QA Profile')
    v=new_doc('Underwriting Product Version',insurance_product=p.name,insurance_class=c.name,insurance_profile=profile.name,effective_from='2026-01-01',effective_to='2026-12-31',coverages=[dict(coverage_name='Collision',is_mandatory=1,base_premium_rate=3,deductible=100,maximum_sum_insured=1000000)],factors=[dict(factor_name='Age',factor_value='Adult',rate_adjustment_type='Discount',rate_adjustment_percent=10)]).insert()
    args=dict(prospect_name='QA prospect',product_version=v.name,quotation_date='2026-06-01',valid_till='2026-06-30',covers=[dict(coverage_name='Collision',sum_insured=100000)],selected_factors=[dict(factor_name='Age',factor_value='Adult')])
    q=new_doc('Underwriting Quotation',**args).insert()
    assert q.gross_premium==2700
    assert get_doc(q.doctype,q.name).gross_premium==2700
    with pytest.raises(ValidationError):new_doc('Underwriting Quotation',**dict(args,selected_factors=[])).insert()
    with pytest.raises(ValidationError):new_doc('Underwriting Quotation',**dict(args,valid_till='2027-01-01')).insert()
    with pytest.raises(ValidationError):new_doc('Underwriting Quotation',**dict(args,covers=[dict(coverage_name='Collision',sum_insured=1000001)])).insert()
    v.effective_to='2027-01-01'
    with pytest.raises(ValidationError):v.save()
    q.gross_premium=1
    with pytest.raises(ValidationError):q.save()
    r=new_doc('Underwriting Risk Assessment',quotation=q.name,assessment_date='2026-06-02',risk_factors='QA',risk_score=30,recommendation='Review').insert()
    a=new_doc('Underwriting Authority',authority_name='QA',insurance_class=c.name,maximum_sum_insured=50000,currency='NGN').insert()
    with pytest.raises(ValidationError):new_doc('Underwriting Case',quotation=q.name,risk_assessment=r.name,authority=a.name).insert()
    u=new_doc('Underwriting Case',quotation=q.name,risk_assessment=r.name,authority=a.name,referral_reason='Above limit').insert()
    assert u.authority_exceeded==1
    assert report_to_xlsx(run_report('Underwriting Quotation Summary'))[:2]==b'PK'
    from velora import workflows
    workflows.save_definition(dict(name='QA Review',doctype='Underwriting Review',state_field='workflow_state',initial_state='Pending',states=[dict(name='Pending'),dict(name='Reviewed',is_final=True,locks_content=True,allows_submit=True)],transitions=[dict(action='Review',from_state='Pending',to_state='Reviewed',roles=['System Manager'])]))
    review=new_doc('Underwriting Review',underwriting_case=u.name,review_notes='QA').insert()
    assert review.referral_required==1
    wf=workflows.document_workflow(review.doctype,review.name)
    assert wf["state"]=="Pending"
    with pytest.raises(ValidationError):
        new_doc('Policy Contract',underwriting_case=u.name,underwriting_review=review.name,proposed_inception='2026-06-15',proposed_expiry='2027-06-14').insert()
    workflows.act(wf["instance_id"],"Review")
    assert get_doc(review.doctype,review.name).workflow_state=="Reviewed"
    args=dict(underwriting_case=u.name,proposed_inception='2026-06-15',proposed_expiry='2027-06-14')
    contract=new_doc('Policy Contract',underwriting_review=review.name,**args).insert()
    assert contract.review_readiness=='Review evidence recorded - not authority to bind'
    unreviewed=new_doc('Policy Contract',review_readiness='Fake approval',**args).insert()
    assert unreviewed.review_readiness=='No completed review linked'
    assert contract.quoted_premium==2700 and contract.contract_coverages[0].deductible==100
    assert contract.coverage_status=='Proposal only - not insured'
    with pytest.raises(ValidationError):new_doc('Policy Contract',**dict(args,proposed_inception='2026-07-01')).insert()
    with pytest.raises(ValidationError):contract.submit()
    change=new_doc('Policy Amendment',insurance_contract=contract.name,change_type='Renewal',requested_effective_date='2027-06-15',reason='QA').insert()
    assert 'no effect' in change.processing_status
    with pytest.raises(ValidationError):new_doc('Policy Amendment',insurance_contract=contract.name,change_type='Renewal',requested_effective_date='2026-06-20',reason='QA').insert()
    co=new_doc('Coinsurance Arrangement',insurance_contract=contract.name,own_share_percent=60,participating_insurers=[dict(insurer_name='QA insurer',share_percent=40)]).insert()
    assert co.own_allocated_premium==1620 and co.participating_insurers[0].allocated_premium==1080
    with pytest.raises(ValidationError):new_doc('Coinsurance Arrangement',insurance_contract=contract.name,own_share_percent=60,participating_insurers=[dict(insurer_name='QA insurer',share_percent=30)]).insert()
    schedule=new_doc('Premium Schedule',insurance_contract=contract.name,instalments=[dict(due_date='2026-06-15',instalment_amount=1350),dict(due_date='2026-07-15',instalment_amount=1350)]).insert()
    assert schedule.scheduled_premium==2700
    with pytest.raises(ValidationError):new_doc('Premium Schedule',insurance_contract=contract.name,instalments=[dict(due_date='2026-06-15',instalment_amount=100)]).insert()
    assert report_to_xlsx(run_report('Policy Contract Preparation Summary'))[:2]==b'PK'
    n_args=dict(insurance_contract=contract.name,loss_date='2026-06-20',notification_date='2026-06-21',coverage_name='Collision',loss_description='QA loss',external_reference='QA evidence')
    n=new_doc('Loss Notification',**n_args).insert()
    assert 'Unverified' in n.eligibility_status
    with pytest.raises(ValidationError,match='Duplicate loss reference'):new_doc('Loss Notification',**dict(n_args,external_reference=' QA EVIDENCE ')).insert()
    for bad in [dict(loss_date='2026-06-01'),dict(coverage_name='Unknown'),dict(notification_date='2026-06-19')]:
        with pytest.raises(ValidationError):new_doc('Loss Notification',**dict(n_args,**bad)).insert()
    claim=new_doc('Loss Claim',loss_notification=n.name,claimant_name='QA',claimed_amount=5000).insert()
    with pytest.raises(ValidationError,match='claim already exists'):new_doc('Loss Claim',loss_notification=n.name,claimant_name='QA',claimed_amount=5000).insert()
    aa=dict(loss_claim=claim.name,assessment_date='2026-06-22',assessor_name='QA',evidence_reference='QA report',assessment_notes='QA only',assessed_loss=4000)
    a=new_doc('Claim Assessment',**aa).insert()
    assert a.estimated_indemnity==3900 and a.currency=='NGN'
    with pytest.raises(ValidationError):new_doc('Claim Assessment',**dict(aa,assessed_loss=6000)).insert()
    reserve=new_doc('Claim Reserve Proposal',claim_assessment=a.name,reserve_date='2026-06-22',proposed_reserve=3900,reason='QA estimate').insert()
    assert 'no reserve movement' in reserve.reserve_status
    with pytest.raises(ValidationError):new_doc('Claim Reserve Proposal',claim_assessment=a.name,reserve_date='2026-06-22',proposed_reserve=3901,reason='QA').insert()
    s=new_doc('Claim Settlement Proposal',claim_assessment=a.name,settlement_date='2026-06-23',proposed_amount=1000,settlement_type='Partial').insert()
    assert 'no payment' in s.settlement_status
    with pytest.raises(ValidationError):new_doc('Claim Settlement Proposal',claim_assessment=a.name,settlement_date='2026-06-23',proposed_amount=1000,settlement_type='Final').insert()
    with pytest.raises(ValidationError):s.submit()
    recovery=new_doc('Claim Recovery Estimate',claim_assessment=a.name,recovery_type='Salvage',counterparty='QA',evidence_reference='QA quote',estimated_recovery=100).insert()
    assert 'no recognised' in recovery.recovery_status
    assert report_to_xlsx(run_report('Loss Notification Summary'))[:2]==b'PK'

    reinsurer=new_doc('Reinsurer',reinsurer_name='QA Re',registration_reference='QA',country='NG').insert()
    ga=dict(reinsurer=reinsurer.name,agreement_reference='QA Treaty',insurance_class=v.insurance_class,agreement_type='Quota Share',effective_from='2026-01-01',effective_to='2027-12-31',agreement_currency='NGN',share_percent=40,commission_percent=20,attachment=0,layer_limit=0)
    g=new_doc('Reinsurance Agreement',**ga).insert()
    with pytest.raises(ValidationError):new_doc('Reinsurance Agreement',**dict(ga,share_percent=101)).insert()
    ea=dict(agreement=g.name,insurance_contract=contract.name,evidence_reference='QA terms')
    e=new_doc('Reinsurance Cession Estimate',**ea).insert()
    assert e.ceded_premium==1080 and e.retained_premium==1620 and e.ceding_commission==216
    rec=new_doc('Reinsurance Recovery Estimate',cession_estimate=e.name,claim_assessment=a.name).insert()
    assert rec.estimated_recovery==1560 and rec.retained_indemnity==2340
    layer=new_doc('Reinsurance Agreement',**dict(ga,agreement_type='Per Risk Excess of Loss',share_percent=0,commission_percent=0,attachment=1000,layer_limit=2000)).insert()
    le=new_doc('Reinsurance Cession Estimate',**dict(ea,agreement=layer.name)).insert()
    lr=new_doc('Reinsurance Recovery Estimate',cession_estimate=le.name,claim_assessment=a.name).insert()
    assert lr.estimated_recovery==2000 and lr.retained_indemnity==1900
    wrong=new_doc('Reinsurance Agreement',**dict(ga,agreement_currency='USD')).insert()
    with pytest.raises(ValidationError):new_doc('Reinsurance Cession Estimate',**dict(ea,agreement=wrong.name)).insert()
    with pytest.raises(ValidationError):e.submit()
    assert report_to_xlsx(run_report('Reinsurance Estimate Summary'))[:2]==b'PK'


def test_life_preparation():
    profile=new_doc('Insurer Profile',profile_name='QA Life',business_type='Life Assurance',licence_reference='QA ONLY').insert()
    c=new_doc('Class of Business',class_name='Life',class_code='Life',business_type='Life Assurance').insert()
    p=product('LIFE1',product_name='QA Life',product_type='Life',class_of_business='Life')
    v=new_doc('Underwriting Product Version',insurance_product=p.name,insurance_class=c.name,insurance_profile=profile.name,effective_from='2026-01-01',effective_to='2027-12-31',coverages=[dict(coverage_name='Death',is_mandatory=1,base_premium_rate=1,deductible=0,maximum_sum_insured=1000000)]).insert()
    ma=dict(table_reference='QA only',effective_from='2026-01-01',effective_to='2027-12-31',evidence_reference='Synthetic fixture',rates=[dict(age=40,annual_probability_percent=0.5)])
    m=new_doc('Mortality Table',**ma).insert()
    with pytest.raises(ValidationError):new_doc('Mortality Table',**dict(ma,rates=[dict(age=40,annual_probability_percent=101)])).insert()
    with pytest.raises(ValidationError):new_doc('Mortality Table',**dict(ma,rates=ma['rates']*2)).insert()
    def terms(kind):return new_doc('Life Product Terms',product_version=v.name,benefit_type=kind,mortality_table=m.name,expense_loading_percent=20,evidence_reference='QA').insert()
    term=terms('Term Life');group=terms('Group Term Life');ann=terms('Annuity');end=terms('Endowment')
    pa=dict(life_terms=term.name,valuation_date='2026-06-01',age=40,death_benefit=100000)
    est=new_doc('Life Premium Estimate',**pa).insert()
    assert est.expected_claim_cost==500 and est.expense_loading==100 and est.estimated_annual_premium==600
    with pytest.raises(ValidationError):new_doc('Life Premium Estimate',**dict(pa,age=41)).insert()
    with pytest.raises(ValidationError):new_doc('Life Premium Estimate',**dict(pa,valuation_date='2028-01-01')).insert()
    with pytest.raises(ValidationError):est.submit()
    ga=dict(life_terms=group.name,valuation_date='2026-06-01',evidence_reference='QA',members=[dict(member_reference='M1',age=40,death_benefit=100000),dict(member_reference='M2',age=40,death_benefit=200000)])
    g=new_doc('Group Life Estimate',**ga).insert();assert g.estimated_annual_premium==1800
    with pytest.raises(ValidationError):new_doc('Group Life Estimate',**dict(ga,members=[ga['members'][0]]*2)).insert()
    a=new_doc('Annuity Estimate',life_terms=ann.name,valuation_date='2026-06-01',evidence_reference='QA',annual_payment=1000,payment_years=2,discount_rate_percent=10).insert();assert a.present_value==1735.54
    q=new_doc('Underwriting Quotation',prospect_name='QA Life',product_version=v.name,quotation_date='2026-06-01',valid_till='2026-06-30',covers=[dict(coverage_name='Death',sum_insured=100000)]).insert()
    risk=new_doc('Underwriting Risk Assessment',quotation=q.name,assessment_date='2026-06-02',risk_factors='QA',risk_score=10,recommendation='Review').insert()
    auth=new_doc('Underwriting Authority',authority_name='QA life',insurance_class=c.name,maximum_sum_insured=200000,currency='NGN').insert()
    u=new_doc('Underwriting Case',quotation=q.name,risk_assessment=risk.name,authority=auth.name).insert()
    contract=new_doc('Policy Contract',underwriting_case=u.name,proposed_inception='2026-06-15',proposed_expiry='2027-06-14').insert()
    na=dict(insurance_contract=contract.name,evidence_reference='QA',nominees=[dict(beneficiary_reference='B1',relationship='Spouse',share_percent=60),dict(beneficiary_reference='B2',relationship='Other',share_percent=40)])
    new_doc('Beneficiary Nomination',**na).insert()
    with pytest.raises(ValidationError):new_doc('Beneficiary Nomination',**dict(na,nominees=na['nominees'][:1])).insert()
    ba=dict(insurance_contract=contract.name,life_terms=end.name,valuation_date='2027-06-14',evidence_reference='QA',benefit_event='Maturity',coverage_name='Death',documented_cash_value=50000,documented_charge=1000)
    b=new_doc('Life Benefit Estimate',**ba).insert();assert b.estimated_benefit==49000
    with pytest.raises(ValidationError):new_doc('Life Benefit Estimate',**dict(ba,documented_charge=50001)).insert()
    loan=dict(insurance_contract=contract.name,life_terms=end.name,valuation_date='2026-07-01',evidence_reference='QA',documented_eligible_cash_value=50000,maximum_advance_percent=80,requested_principal=30000,annual_interest_percent=10)
    l=new_doc('Policy Loan Estimate',**loan).insert();assert l.maximum_loan==40000 and l.illustrative_annual_interest==3000
    with pytest.raises(ValidationError):new_doc('Policy Loan Estimate',**dict(loan,requested_principal=40001)).insert()
    assert report_to_xlsx(run_report('Life Estimate Summary'))[:2]==b'PK'

def test_actuarial_scenarios():
    curve_args=dict(valuation_date='2026-12-31',currency='NGN',evidence_reference='Synthetic curve',points=[dict(year=1,spot_rate_percent=10)])
    curve=new_doc('Actuarial Discount Curve',**curve_args).insert()
    with pytest.raises(ValidationError):new_doc('Actuarial Discount Curve',**dict(curve_args,points=curve_args['points']*2)).insert()
    cells=[dict(origin_year=2025,development_year=0,cumulative_paid=100),dict(origin_year=2025,development_year=1,cumulative_paid=150),dict(origin_year=2026,development_year=0,cumulative_paid=200)]
    ta=dict(valuation_date='2026-12-31',currency='NGN',evidence_reference='Synthetic triangle',cells=cells)
    t=new_doc('Claims Development Estimate',**ta).insert();assert t.latest_paid==350 and t.estimated_ultimate==450 and t.estimated_unpaid==100
    with pytest.raises(ValidationError):new_doc('Claims Development Estimate',**dict(ta,cells=cells[:2])).insert()
    ga=dict(portfolio_reference='QA',group_reference='QA2026',cohort_start='2026-01-01',cohort_end='2026-12-31',currency='NGN',measurement_model='GMM',profitability_category='Other',evidence_reference='Synthetic group')
    g=new_doc('IFRS 17 Contract Group',**ga).insert()
    ma=dict(measurement_group=g.name,discount_curve=curve.name,valuation_date='2026-12-31',evidence_reference='Synthetic expected cashflows',cashflows=[dict(year=1,expected_inflow=1100,expected_outflow=880)],documented_risk_adjustment=50)
    m=new_doc('IFRS 17 Initial Measurement',**ma).insert();assert m.pv_inflows==1000 and m.pv_outflows==800 and m.estimated_csm==150 and m.estimated_initial_loss==0
    loss=new_doc('IFRS 17 Initial Measurement',**dict(ma,documented_risk_adjustment=250)).insert();assert loss.estimated_initial_loss==50 and loss.estimated_csm==0
    for model in ['PAA','VFA']:
        alt=new_doc('IFRS 17 Contract Group',**dict(ga,measurement_model=model)).insert()
        with pytest.raises(ValidationError):new_doc('IFRS 17 Initial Measurement',**dict(ma,measurement_group=alt.name)).insert()
    with pytest.raises(ValidationError):m.submit()
    assert report_to_xlsx(run_report('IFRS 17 Measurement Scenario Summary'))[:2]==b'PK'

def test_financial_preparation():
    args=dict(as_of_date='2026-12-31',currency='NGN',evidence_reference='Synthetic only',balance_category='Premium Receivable',operational_reference='TEST SUBLEDGER',accounting_reference='TEST GL',operational_balance=1000,accounting_balance=900)
    d=new_doc('Policy Balance Reconciliation',**args).insert();assert d.difference==100 and d.reconciliation_result=='Difference requires investigation'
    m=new_doc('Policy Balance Reconciliation',**dict(args,accounting_balance=1000)).insert();assert m.difference==0 and 'unverified' in m.reconciliation_result
    with pytest.raises(ValidationError):new_doc('Policy Balance Reconciliation',**dict(args,accounting_balance=-1)).insert()
    with pytest.raises(ValidationError):d.submit()
    sa=dict(as_of_date='2026-12-31',currency='NGN',evidence_reference='Synthetic',method_reference='Illustrative only',documented_eligible_capital=80,documented_required_capital=100)
    s=new_doc('Solvency Scenario',**sa).insert();assert s.capital_surplus==-20 and s.coverage_percent==80
    with pytest.raises(ValidationError):new_doc('Solvency Scenario',**dict(sa,documented_required_capital=0)).insert()
    ra=dict(return_reference='QA',regulator='Test regulator',requirement_reference='Test requirement',period_start='2026-01-01',period_end='2026-12-31',due_date='2027-01-31',evidence_reference='Synthetic only')
    new_doc('Insurer Regulatory Return',**ra).insert()
    with pytest.raises(ValidationError):new_doc('Insurer Regulatory Return',**dict(ra,due_date='2026-12-01')).insert()
    for name in ('Policy Reconciliation Review Summary','Solvency Scenario Summary','Insurer Regulatory Return Preparation Summary'):
        assert report_to_xlsx(run_report(name))[:2]==b'PK'

def test_operations():
    from velora import get_list
    contract=get_doc('Policy Contract',get_list('Policy Contract',fields=['name'])[0]['name'])
    pa=dict(partner_name='QA distribution',partner_type='Broker',appointment_reference='QA',effective_from='2026-01-01',effective_to='2027-12-31')
    p=new_doc('Underwriting Distribution Partner',**pa).insert()
    with pytest.raises(ValidationError):new_doc('Underwriting Distribution Partner',**dict(pa,effective_to='2025-12-31')).insert()
    args=dict(insurance_contract=contract.name,distribution_partner=p.name,agreement_reference='QA',calculation_date=str(contract.proposed_inception),commission_percent=10)
    c=new_doc('Underwriting Commission Estimate',**args).insert(); assert c.estimated_commission==round(float(contract.quoted_premium)*.1,2)
    with pytest.raises(ValidationError):new_doc('Underwriting Commission Estimate',**dict(args,commission_percent=101)).insert()
    with pytest.raises(ValidationError):c.submit()
    s=dict(insurance_contract=contract.name,request_reference='QA',request_date='2026-06-01',request_category='Complaint',description='QA',due_date='2026-06-10')
    new_doc('Policy Service Request',**s).insert()
    with pytest.raises(ValidationError):new_doc('Policy Service Request',**dict(s,due_date='2026-05-01')).insert()
    f=new_doc('Policy Operational Follow Up',source_category='Renewal',source_reference=contract.name,review_date=str(contract.proposed_expiry)).insert(); assert f.days_until_reference==0
    for name in ('Underwriting Distribution Partner Summary','Underwriting Commission Estimate Summary','Policy Service Summary','Policy Operational Follow Up Summary'):
        assert report_to_xlsx(run_report(name))[:2]==b'PK'

def test_product_version_release():
    from velora import workflows
    p=product('RELEASE',class_of_business='ReleaseGeneral')
    c=new_doc('Class of Business',class_name='Release motor',class_code='ReleaseGeneral',business_type='General Insurance').insert()
    profile=get_doc('Insurer Profile','QA Profile')
    args=dict(insurance_product=p.name,insurance_class=c.name,insurance_profile=profile.name,effective_from='2026-01-01',effective_to='2026-12-31',coverages=[dict(coverage_name='Collision',is_mandatory=1,base_premium_rate=3,deductible=100,maximum_sum_insured=1000000)],release_evidence='QA-only wording and tariff review')
    unapproved=new_doc('Underwriting Product Version',**args).insert()
    with pytest.raises(ValidationError):unapproved.submit()
    workflows.save_definition(dict(name='QA Product Release',doctype='Underwriting Product Version',state_field='workflow_state',initial_state='Pending',states=[dict(name='Pending'),dict(name='Released',is_final=True,locks_content=True,allows_submit=True)],transitions=[dict(action='Release',from_state='Pending',to_state='Released',roles=['System Manager'])]))
    v=new_doc('Underwriting Product Version',**args).insert()
    with pytest.raises(ValidationError):v.submit()
    wf=workflows.document_workflow(v.doctype,v.name)
    workflows.act(wf['instance_id'],'Release')
    v.reload();v.coverages[0].base_premium_rate=99
    with pytest.raises(ValidationError):v.submit()
    v.reload();v.submit();assert v.docstatus==1
    q=new_doc('Underwriting Quotation',prospect_name='QA release',product_version=v.name,quotation_date='2026-06-01',valid_till='2026-06-30',covers=[dict(coverage_name='Collision',sum_insured=100000)]).insert()
    r=new_doc('Underwriting Risk Assessment',quotation=q.name,assessment_date='2026-06-02',risk_factors='QA',risk_score=30,recommendation='Review').insert()
    a=new_doc('Underwriting Authority',authority_name='QA Release',insurance_class=c.name,maximum_sum_insured=100000,currency='NGN').insert()
    u=new_doc('Underwriting Case',quotation=q.name,risk_assessment=r.name,authority=a.name).insert()
    with pytest.raises(ValidationError):v.cancel()
    v.reload();v.cancel(reason='QA withdrawal');assert v.docstatus==2
    with pytest.raises(ValidationError):new_doc('Underwriting Quotation',prospect_name='QA',product_version=v.name,quotation_date='2026-06-01',valid_till='2026-06-30',covers=[dict(coverage_name='Collision',sum_insured=100000)]).insert()
    with pytest.raises(ValidationError):new_doc('Policy Contract',underwriting_case=u.name,proposed_inception='2026-06-15',proposed_expiry='2026-12-31').insert()

def test_operational_issuance_and_advance(monkeypatch):
    from datetime import date, timedelta
    from velora import workflows, get_list
    from velora.meta.registry import registry
    today=date.today(); start=today-timedelta(days=1); expiry=today+timedelta(days=30)
    def setup_wf(dt, label):
        workflows.save_definition(dict(name=label,doctype=dt,state_field='workflow_state',initial_state='Pending',states=[dict(name='Pending'),dict(name='Approved',is_final=True,locks_content=True,allows_submit=True)],transitions=[dict(action='Approve',from_state='Pending',to_state='Approved',roles=['System Manager'])]))
    def approve(d):
        wf=workflows.document_workflow(d.doctype,d.name);workflows.act(wf['instance_id'],'Approve');return d.reload()
    p=product('OP-ISSUE',class_of_business='Operational')
    c=new_doc('Class of Business',class_name='Operational motor',class_code='Operational',business_type='General Insurance').insert()
    profile=get_doc('Insurer Profile','QA Profile')
    v=new_doc('Underwriting Product Version',insurance_product=p.name,insurance_class=c.name,insurance_profile=profile.name,effective_from=start,effective_to=expiry,coverages=[dict(coverage_name='Collision',is_mandatory=1,base_premium_rate=3,deductible=100,maximum_sum_insured=1000000)],release_evidence='Synthetic product approval').insert()
    wf=workflows.document_workflow(v.doctype,v.name);workflows.act(wf['instance_id'],'Release');v.reload().submit()
    q=new_doc('Underwriting Quotation',prospect_name='QA operational customer',product_version=v.name,quotation_date=start,valid_till=expiry,covers=[dict(coverage_name='Collision',sum_insured=100000)]).insert()
    r=new_doc('Underwriting Risk Assessment',quotation=q.name,assessment_date=start,risk_factors='QA',risk_score=20,recommendation='Review').insert()
    a=new_doc('Underwriting Authority',authority_name='QA operational',insurance_class=c.name,maximum_sum_insured=100000,currency='NGN').insert()
    u=new_doc('Underwriting Case',quotation=q.name,risk_assessment=r.name,authority=a.name).insert()
    review=new_doc('Underwriting Review',underwriting_case=u.name,review_notes='QA review').insert()
    wf=workflows.document_workflow(review.doctype,review.name);workflows.act(wf['instance_id'],'Review')
    setup_wf('Policy Contract','QA Operational Contract');setup_wf('Premium Advance Collection','QA Advance Collection')
    contract=new_doc('Policy Contract',underwriting_case=u.name,underwriting_review=review.name,proposed_inception=today,proposed_expiry=expiry,binding_evidence='Synthetic signed terms, legal and tax review').insert()
    with pytest.raises(ValidationError):contract.submit()
    approve(contract)
    setup_wf('Premium Note','QA Premium Note')
    from velora import printing
    debit_args=dict(note_type='Original Debit Note',policy_contract=contract.name,transaction_date=today,confirm_direct_untaxed=1,evidence_reference='QA direct untaxed premium terms')
    dn=new_doc('Premium Note',**debit_args).insert()
    assert dn.amount==3000 and not dn.financial_reference
    with pytest.raises(ValidationError,match='active premium note'):new_doc('Premium Note',**debit_args).insert()
    with pytest.raises(ValidationError):dn.submit()
    from velora_nexsure.print_setup import install_formats
    install_formats()
    fmt=printing.formats_for('Premium Note')[0]['id']
    assert 'DRAFT / NON-OPERATIVE' in printing.render(fmt,'Premium Note',dn.name)
    approve(dn).submit()
    assert 'PREMIUM DEBIT NOTE' in printing.render(fmt,'Premium Note',dn.name)
    assert report_to_xlsx(run_report('Premium Note Register'))[:2]==b'PK'
    if 'velora_erp' not in registry.apps:
        with pytest.raises(ValidationError,match='requires VeloraERP'):contract.submit()
        with pytest.raises(ValidationError,match='requires VeloraERP'):new_doc('Premium Advance Collection',policy_contract=contract.name,receipt_date=today,bank_account='missing',advance_liability_account='missing',payment_reference='QA',collection_evidence='QA').insert()
        for dt in ('Policy Premium Refund', 'Claim Admission', 'Claim Disbursement', 'Claim Reserve Movement', 'Return Premium'):
            with pytest.raises(ValidationError,match='requires VeloraERP'):new_doc(dt).insert()
        return
    # Native ERP fixture in isolated test company; no changes to customer chart.
    from velora_erp.setup import after_install
    from velora_erp.finance.engine import get_account_balance
    monkeypatch.setenv('VELORA_CHART','blank');after_install()
    y='QA-ISSUE-FY'; new_doc('Financial Year',year_name=y,start_date=start,end_date=expiry,status='Open',is_current=1).insert()
    new_doc('Financial Period',period_name='QA-ISSUE-P1',financial_year=y,period_number=1,start_date=start,end_date=expiry,status='Open').insert()
    for code,typ in [('QA-A','Asset'),('QA-L','Liability')]:new_doc('Account Group',group_code=code,group_name=code,root_type=typ,is_group=0).insert()
    bank=new_doc('Account',account_code='QA-1000',account_name='QA Bank',account_group='QA-A',account_type='BANK',is_control_account=1,control_account_type='Bank').insert()
    advance=new_doc('Account',account_code='QA-2300',account_name='QA Premium Advance',account_group='QA-L',account_type='ACCRUAL').insert()
    ba=new_doc('Bank Account',account_code='QA-BA',account_name='QA Bank',gl_account=bank.name,currency='NGN').insert()
    with pytest.raises(ValidationError, match='Configure Underwriting Accounting Settings'):
        new_doc('Premium Advance Collection',policy_contract=contract.name,receipt_date=today,payment_reference='QA-MISSING',collection_evidence='QA').insert()
    assert sorted(r.values['status'] for r in run_report('Accounting Mapping Readiness').rows)==['Missing configuration']*4+['Optional default not set']*2
    with pytest.raises(ValidationError, match='Invalid Liability account mapping'):
        new_doc('Underwriting Accounting Settings',configuration_name='Default',premium_advance_account=bank.name).insert()
    settings=new_doc('Underwriting Accounting Settings',configuration_name='Default',premium_advance_account=advance.name,collection_bank_account=ba.name,claims_bank_account=ba.name).insert()
    with pytest.raises(ValidationError, match='differs from configured'):
        new_doc('Premium Advance Collection',policy_contract=contract.name,receipt_date=today,payment_reference='QA-OVERRIDE',collection_evidence='QA',advance_liability_account=bank.name).insert()
    args=dict(policy_contract=contract.name,receipt_date=today,bank_account=ba.name,advance_liability_account=advance.name,payment_reference='QA-ADV-1',collection_evidence='Synthetic bank evidence')
    with pytest.raises(ValidationError):contract.submit()
    unrelated=new_doc('Receipt',receipt_date=today,posting_date=today,purpose='Other Receipt',currency='NGN',exchange_rate=1,payment_method='Bank Transfer',bank_account=ba.name,external_reference=' qa-adv-1 ',received_from=contract.policyholder_name,lines=[dict(account=advance.name,entry_side='Credit',amount=3000)]).insert()
    with pytest.raises(ValidationError,match='existing ERP Receipt'):new_doc('Premium Advance Collection',**args).insert()
    unrelated.delete(reason='Synthetic duplicate test')
    coll=new_doc('Premium Advance Collection',**{k:v for k,v in args.items() if k not in ('bank_account','advance_liability_account')}).insert()
    assert coll.bank_account==ba.name and coll.advance_liability_account==advance.name
    assert coll.premium_amount==3000
    with pytest.raises(ValidationError):coll.submit()
    with pytest.raises(ValidationError):new_doc('Premium Advance Collection',**dict(args,payment_reference='QA-ADV-2')).insert()
    approve(coll).submit();assert coll.docstatus==1
    rr=get_list('Receipt',filters={'source_doctype':coll.doctype,'source_document':coll.name},fields=['name']);assert len(rr)==1
    receipt=get_doc('Receipt',rr[0]['name']);assert receipt.docstatus==0 and get_account_balance(advance.name)==0
    receipt.lines[0].amount=2999
    with pytest.raises(ValidationError):receipt.save()
    receipt.reload()
    receipt.lines[0].settlement_reference='unauthorised'
    with pytest.raises(ValidationError):receipt.save()
    receipt.reload()
    with pytest.raises(ValidationError):contract.reload().submit()
    receipt.submit();receipt.reload();assert receipt.posting_batch
    assert get_account_balance(bank.name)==3000 and get_account_balance(advance.name)==-3000
    with pytest.raises(ValidationError):coll.reload().cancel(reason='QA receipt exists')
    cancelled_receipt=receipt.name
    receipt.reload().cancel(reason='QA correction before issuance')
    assert get_list('Posting Cancellation Log',filters={'source_doctype':'Receipt','source_name':cancelled_receipt},fields=['name'])
    assert get_account_balance(bank.name)==0 and get_account_balance(advance.name)==0
    with pytest.raises(ValidationError):contract.reload().submit()
    receipt=new_doc('Receipt',receipt_date=today,posting_date=today,purpose='Other Receipt',currency='NGN',exchange_rate=1,payment_method='Bank Transfer',bank_account=ba.name,source_doctype=coll.doctype,source_document=coll.name,external_reference=coll.payment_reference,received_from=contract.policyholder_name,lines=[dict(account=advance.name,entry_side='Credit',amount=3000)]).insert().submit().reload()
    assert receipt.posting_batch and get_account_balance(bank.name)==3000 and get_account_balance(advance.name)==-3000
    contract.reload().submit();assert contract.docstatus==1 and contract.bound_receipt==receipt.name
    assert report_to_xlsx(run_report('Policy Contract Preparation Summary'))[:2]==b'PK'
    intake=dict(insurance_contract=contract.name,loss_date=today,notification_date=today,coverage_name='Collision',loss_description='Synthetic issued policy loss',external_reference='ISSUED-QA')
    n=new_doc('Loss Notification',**intake).insert()
    assert n.eligibility_status=='Issued policy dates matched - coverage review pending'
    with pytest.raises(ValidationError,match='future dated'):new_doc('Loss Notification',**dict(intake,external_reference='FUTURE-QA',notification_date=today+timedelta(days=1))).insert()
    with pytest.raises(ValidationError):receipt.cancel(reason='QA blocked')
    from velora.exceptions import PermissionDenied
    with pytest.raises((ValidationError,PermissionDenied)):contract.cancel(reason='QA blocked')
    assert get_account_balance(bank.name)==3000 and get_account_balance(advance.name)==-3000
    # Actual claim admission and financial settlement against an issued policy.
    for dt in ('Claim Admission','Claim Disbursement','Policy Premium Refund','Claim Reserve Movement'):
        setup_wf(dt,'QA '+dt)
    claim=new_doc('Loss Claim',loss_notification=n.name,claimant_name=contract.policyholder_name,claimed_amount=1100).insert()
    assessment=new_doc('Claim Assessment',loss_claim=claim.name,assessment_date=today,assessor_name='QA Adjuster',evidence_reference='QA evidence',assessment_notes='Synthetic approved covered loss',assessed_loss=1100).insert()
    assert assessment.estimated_indemnity==1000
    new_doc('Account Group',group_code='QA-E',group_name='QA-E',root_type='Expense',is_group=0).insert()
    expense=new_doc('Account',account_code='QA-5000',account_name='QA Claims Expense',account_group='QA-E',account_type='OPERATING_EXPENSE').insert()
    liability=new_doc('Account',account_code='QA-2400',account_name='QA Claims Payable',account_group='QA-L',account_type='ACCRUAL').insert()
    settings.claims_expense_account=expense.name;settings.claims_liability_account=liability.name;settings.save()
    adargs=dict(claim_assessment=assessment.name,transaction_date=today,coverage_evidence='QA entitlement and coverage reviewed',accounting_evidence='QA incremental liability not previously recognised',policy_reference='QA approved accounting basis',previously_recognised_amount=0,expense_account=expense.name,liability_account=liability.name,evidence_reference='QA admission')
    with pytest.raises(ValidationError,match='Existing recognised liabilities'):new_doc('Claim Admission',**dict(adargs,previously_recognised_amount=100)).insert()
    admission=new_doc('Claim Admission',**adargs).insert()
    with pytest.raises(ValidationError):admission.submit()
    with pytest.raises(ValidationError,match='Only one active admission'):new_doc('Claim Admission',**adargs).insert()
    approve(admission)
    # Inject a failure *after* actual native posting to prove the enclosing
    # document transaction rolls back source, batch and ledger together.
    from velora_erp.finance import adapters
    original_post = adapters.post_source_document
    def fail_after_post(src, adapter):
        original_post(src, adapter)
        raise ValidationError('Synthetic post-write failure')
    with monkeypatch.context() as mp:
        mp.setattr(adapters, 'post_source_document', fail_after_post)
        with pytest.raises(ValidationError,match='Synthetic post-write failure'):admission.submit()
    assert admission.reload().docstatus==0 and get_account_balance(expense.name)==0 and get_account_balance(liability.name)==0
    assert not get_list('Financial Posting Batch',filters={'source_doctype':'Claim Admission','source_name':admission.name},fields=['name'])
    admission.submit();admission.reload()
    assert admission.admitted_amount==1000 and admission.outstanding_amount==1000
    assert get_account_balance(expense.name)==1000 and get_account_balance(liability.name)==-1000
    assert get_doc('Loss Claim',claim.name).claim_status=='Admitted - unpaid'
    def revised(loss):
        return new_doc('Claim Assessment',loss_claim=claim.name,assessment_date=today,assessor_name='QA Adjuster',evidence_reference='QA revised evidence',assessment_notes='Revised covered loss',assessed_loss=loss).insert()
    def movement(assessment):
        return new_doc('Claim Reserve Movement',claim_admission=admission.name,revised_assessment=assessment.name,transaction_date=today,reason='QA revision',accounting_evidence='QA incremental reserve movement',evidence_reference='QA documented assessment').insert()
    mv=movement(revised(900))
    assert mv.movement_amount==-200
    with pytest.raises(ValidationError):mv.submit()
    approve(mv).submit();mv.reload()
    assert get_account_balance(expense.name)==800 and get_account_balance(liability.name)==-800
    assert (admission.reload().settled_amount+admission.outstanding_amount)==800 and admission.outstanding_amount==800
    up=movement(revised(1100));approve(up).submit();up.reload()
    assert up.movement_amount==200 and (admission.reload().settled_amount+admission.outstanding_amount)==1000
    assert get_account_balance(liability.name)==-1000
    def details(name, filters=None):
        result=run_report(name,filters)
        assert report_to_xlsx(result)[:2]==b'PK'
        return [r.values for r in result.rows if r.type=='data']
    report_rows=details('Posted Claim Reserve Movement Register',{'from_date':today,'to_date':today})
    assert sorted(row['movement_amount'] for row in report_rows)==[-200,200]
    assert details('Admitted Claim Balance Register')[0]['recognised']==1000
    with pytest.raises(ValidationError):mv.cancel(reason='QA reject nonlatest correction')
    up.cancel(reason='QA erroneous increase correction')
    assert (admission.reload().settled_amount+admission.outstanding_amount)==800 and get_account_balance(liability.name)==-800
    mv.reload().cancel(reason='QA erroneous release correction')
    assert (admission.reload().settled_amount+admission.outstanding_amount)==1000 and get_account_balance(liability.name)==-1000
    assert get_list('Posting Cancellation Log',filters={'source_doctype':'Claim Reserve Movement','source_name':mv.name},fields=['name'])
    assert details('Posted Claim Reserve Movement Register')==[]
    disargs=dict(claim_admission=admission.name,transaction_date=today,bank_account=ba.name,evidence_reference='QA settlement evidence')
    with pytest.raises(ValidationError,match='exceeds'):new_doc('Claim Disbursement',**dict(disargs,settlement_amount=1001,payment_reference='QA-CD-OVER')).insert()
    partial=new_doc('Claim Disbursement',**dict(disargs,settlement_amount=400,payment_reference='QA-CD-1')).insert()
    with pytest.raises(ValidationError):partial.submit()
    approve(partial).submit()
    with pytest.raises(ValidationError,match='exceeds'):new_doc('Claim Disbursement',**dict(disargs,settlement_amount=601,payment_reference='QA-CD-2')).insert()
    def payment_for(source):
        records=get_list('Payment',filters={'source_doctype':source.doctype,'source_document':source.name,'docstatus':0},fields=['name']);assert len(records)==1
        return get_doc('Payment',records[0]['name'])
    pay=payment_for(partial);pay.lines[0].amount=401
    with pytest.raises(ValidationError):pay.save()
    pay.reload();pay.beneficiary='Another person'
    with pytest.raises(ValidationError):pay.save()
    pay.reload().submit();pay.reload();assert pay.posting_batch
    assert get_account_balance(bank.name)==2600 and get_account_balance(liability.name)==-600
    assert admission.reload().settled_amount==400 and admission.outstanding_amount==600 and admission.settlement_status=='Partially settled'
    # A reserve release may never reduce the recognised claim below an authorised settlement.
    with pytest.raises(ValidationError,match='below authorised settlements'):movement(revised(400))
    paid_release=movement(revised(500));approve(paid_release).submit();paid_release.reload()
    assert get_account_balance(liability.name)==0 and admission.reload().outstanding_amount==0
    assert admission.settlement_status=='Settled'
    assert details('Admitted Claim Balance Register')[0]['recognised']==400
    paid_release.cancel(reason='QA correction of release')
    assert get_account_balance(liability.name)==-600 and admission.reload().outstanding_amount==600
    assert admission.settlement_status=='Partially settled'
    from velora.exceptions import PermissionDenied
    with session_as(Session('guest',frozenset({'Guest'}))):
        with pytest.raises(PermissionDenied):run_report('Admitted Claim Balance Register')
    from velora.exceptions import LinkedDocumentsError
    with pytest.raises((ValidationError,LinkedDocumentsError)):admission.cancel(reason='QA blocked while paid')
    final=new_doc('Claim Disbursement',**dict(disargs,settlement_amount=600,payment_reference='QA-CD-FINAL')).insert()
    approve(final).submit();fp=payment_for(final).submit().reload()
    assert get_account_balance(bank.name)==2000 and get_account_balance(liability.name)==0
    assert admission.reload().settlement_status=='Settled' and admission.outstanding_amount==0
    fp.cancel(reason='Synthetic erroneous payment correction')
    assert get_account_balance(bank.name)==2600 and get_account_balance(liability.name)==-600
    assert admission.reload().outstanding_amount==600
    assert [row['settlement_amount'] for row in details('Posted Claim Disbursement Register')]==[400]
    assert details('Admitted Claim Balance Register')[0]['outstanding_amount']==600
    assert final.reload().payment_status.startswith('Payment cancelled')
    assert get_list('Posting Cancellation Log',filters={'source_doctype':'Payment','source_name':fp.name},fields=['name'])
    final.reload().cancel(reason='Synthetic erroneous settlement authorisation')
    pay.reload().cancel(reason='Synthetic erroneous payment correction')
    partial.reload().cancel(reason='Synthetic erroneous settlement authorisation')
    admission.reload().cancel(reason='Synthetic erroneous admission')
    assert get_account_balance(expense.name)==0 and get_account_balance(liability.name)==0 and get_account_balance(bank.name)==3000
    assert get_list('Posting Cancellation Log',filters={'source_doctype':'Claim Admission','source_name':admission.name},fields=['name'])
    # New policy bound today for a future inception; full refund and rescission.
    q2=new_doc('Underwriting Quotation',prospect_name='QA future policyholder',product_version=v.name,quotation_date=start,valid_till=expiry,covers=[dict(coverage_name='Collision',sum_insured=100000)]).insert()
    r2=new_doc('Underwriting Risk Assessment',quotation=q2.name,assessment_date=start,risk_factors='QA',risk_score=20,recommendation='Review').insert()
    u2=new_doc('Underwriting Case',quotation=q2.name,risk_assessment=r2.name,authority=a.name).insert()
    review2=new_doc('Underwriting Review',underwriting_case=u2.name,review_notes='QA future review').insert()
    wf=workflows.document_workflow(review2.doctype,review2.name);workflows.act(wf['instance_id'],'Review')
    future=new_doc('Policy Contract',underwriting_case=u2.name,underwriting_review=review2.name,proposed_inception=today+timedelta(days=1),proposed_expiry=expiry,binding_evidence='Synthetic future signed terms and tax review').insert()
    approve(future)
    coll2=new_doc('Premium Advance Collection',**dict(args,policy_contract=future.name,payment_reference='QA-ADV-FUTURE')).insert()
    approve(coll2).submit();rr=get_list('Receipt',filters={'source_doctype':coll2.doctype,'source_document':coll2.name},fields=['name']);original=get_doc('Receipt',rr[0]['name']).submit().reload()
    future.reload().submit();assert future.docstatus==1
    refund_args=dict(policy_contract=future.name,transaction_date=today,reason='QA pre-inception rescission',accounting_evidence='QA no insurance revenue or liability recognised from this advance',evidence_reference='QA refund authorisation',payment_reference='QA-REF-1')
    with pytest.raises(ValidationError,match='only before coverage starts'):new_doc('Policy Premium Refund',**dict(refund_args,policy_contract=contract.name)).insert()
    refund=new_doc('Policy Premium Refund',**refund_args).insert()
    assert refund.refund_amount==3000 and refund.original_receipt==original.name
    with pytest.raises(ValidationError):refund.submit()
    with pytest.raises(ValidationError,match='active refund'):new_doc('Policy Premium Refund',**dict(refund_args,payment_reference='QA-REF-2')).insert()
    approve(refund).submit();rp=payment_for(refund)
    with pytest.raises(ValidationError,match='posted refund'):future.reload().cancel(reason='QA premature rescission')
    assert get_account_balance(bank.name)==6000 and get_account_balance(advance.name)==-6000
    rp.lines[0].amount=2999
    with pytest.raises(ValidationError):rp.save()
    rp.reload()
    # Force a failure at the dependent cancellation step after the refund
    # Payment posts; verify that neither payment nor coverage changes survive.
    from velora_nexsure import transaction_closure
    with monkeypatch.context() as mp:
        def fail_cancel(policy):raise ValidationError('Synthetic rescission failure')
        mp.setattr(transaction_closure,'verify_policy_cancellation',fail_cancel)
        with pytest.raises(ValidationError,match='Synthetic rescission failure'):rp.submit()
    assert rp.reload().docstatus==0 and future.reload().docstatus==1
    assert get_account_balance(bank.name)==6000 and get_account_balance(advance.name)==-6000
    assert refund.reload().payment_status=='Awaiting ERP posting'
    rp.submit();rp.reload()
    assert rp.posting_batch and future.reload().docstatus==2
    assert refund.reload().payment_status=='Posted' and refund.erp_payment==rp.name
    assert original.reload().docstatus==1 and coll2.reload().docstatus==1
    assert [row['refund_amount'] for row in details('Posted Policy Premium Refund Register')]==[3000]
    assert get_account_balance(bank.name)==3000 and get_account_balance(advance.name)==-3000
    with pytest.raises(ValidationError):original.cancel(reason='QA genuine receipt must remain')
    with pytest.raises(ValidationError):rp.cancel(reason='QA completed refund correction blocked')
    with pytest.raises(ValidationError):new_doc('Loss Notification',**dict(intake,insurance_contract=future.name,external_reference='QA-REFUNDED',loss_date=today+timedelta(days=1),notification_date=today+timedelta(days=1))).insert()

    # Actual renewal: independent next-term contract, new premium and original preserved.
    next_start=expiry+timedelta(days=1);next_expiry=expiry+timedelta(days=365)
    v2=new_doc('Underwriting Product Version',insurance_product=p.name,insurance_class=c.name,insurance_profile=profile.name,effective_from=start,effective_to=next_expiry,coverages=[dict(coverage_name='Collision',is_mandatory=1,base_premium_rate=3,deductible=100,maximum_sum_insured=1000000)],release_evidence='QA next term version').insert()
    wf=workflows.document_workflow(v2.doctype,v2.name);workflows.act(wf['instance_id'],'Release');v2.reload().submit()
    request=new_doc('Policy Amendment',insurance_contract=contract.name,change_type='Renewal',requested_effective_date=next_start,reason='QA annual renewal request').insert()
    q3=new_doc('Underwriting Quotation',prospect_name=contract.policyholder_name,product_version=v2.name,quotation_date=today,valid_till=next_start,covers=[dict(coverage_name='Collision',sum_insured=100000)]).insert()
    r3=new_doc('Underwriting Risk Assessment',quotation=q3.name,assessment_date=today,risk_factors='QA renewal',risk_score=20,recommendation='Review').insert()
    u3=new_doc('Underwriting Case',quotation=q3.name,risk_assessment=r3.name,authority=a.name).insert()
    review3=new_doc('Underwriting Review',underwriting_case=u3.name,review_notes='QA renewal review').insert()
    wf=workflows.document_workflow(review3.doctype,review3.name);workflows.act(wf['instance_id'],'Review')
    renew_args=dict(underwriting_case=u3.name,underwriting_review=review3.name,proposed_inception=next_start,proposed_expiry=next_expiry,binding_evidence='QA new term signed terms and tax review',renewal_request=request.name,renewal_identity_evidence='QA same customer and verified motor risk')
    with pytest.raises(ValidationError,match='day following'):new_doc('Policy Contract',**dict(renew_args,proposed_inception=expiry)).insert()
    renewed=new_doc('Policy Contract',**renew_args).insert()
    assert renewed.renewed_from==contract.name
    with pytest.raises(ValidationError,match='active successor'):new_doc('Policy Contract',**renew_args).insert()
    approve(renewed)
    coll3=new_doc('Premium Advance Collection',**dict(args,policy_contract=renewed.name,payment_reference='QA-ADV-RENEW')).insert()
    approve(coll3).submit();rr=get_list('Receipt',filters={'source_doctype':coll3.doctype,'source_document':coll3.name},fields=['name']);renewreceipt=get_doc('Receipt',rr[0]['name']).submit().reload()
    renewed.reload().submit();assert renewed.docstatus==1 and renewed.bound_receipt==renewreceipt.name
    assert contract.reload().docstatus==1 and receipt.reload().docstatus==1
    assert get_doc('Policy Amendment',request.name).processing_status==f'Renewal issued - {renewed.name}'
    assert get_account_balance(bank.name)==6000 and get_account_balance(advance.name)==-6000

    # Use the same shared premium-advance account for a distinct direct policy.
    advance_rp=advance  # shared with original, renewed and rescinded policies
    payable=new_doc('Account',account_code='QA-2320',account_name='QA Return Premium Payable',account_group='QA-L',account_type='ACCRUAL').insert()
    q4=new_doc('Underwriting Quotation',prospect_name='QA return customer',product_version=v.name,quotation_date=start,valid_till=expiry,covers=[dict(coverage_name='Collision',sum_insured=100000)]).insert()
    r4=new_doc('Underwriting Risk Assessment',quotation=q4.name,assessment_date=start,risk_factors='QA',risk_score=20,recommendation='Review').insert()
    u4=new_doc('Underwriting Case',quotation=q4.name,risk_assessment=r4.name,authority=a.name).insert()
    review4=new_doc('Underwriting Review',underwriting_case=u4.name,review_notes='QA return review').insert()
    wf=workflows.document_workflow(review4.doctype,review4.name);workflows.act(wf['instance_id'],'Review')
    ret_policy=new_doc('Policy Contract',underwriting_case=u4.name,underwriting_review=review4.name,proposed_inception=today,proposed_expiry=expiry,binding_evidence='Synthetic direct untaxed terms').insert()
    approve(ret_policy)
    ret_dn=new_doc('Premium Note',**dict(debit_args,policy_contract=ret_policy.name)).insert()
    approve(ret_dn).submit()
    settings.premium_advance_account=advance_rp.name;settings.return_premium_payable_account=payable.name;settings.save()
    readiness=run_report('Accounting Mapping Readiness')
    assert len(readiness.rows)==6 and all(r.values['status']=='Valid mapping' for r in readiness.rows)
    assert report_to_xlsx(readiness)
    rc=new_doc('Premium Advance Collection',**dict(args,policy_contract=ret_policy.name,advance_liability_account=advance_rp.name,payment_reference='QA-ADV-RETURN')).insert()
    approve(rc).submit();rr=get_list('Receipt',filters={'source_doctype':rc.doctype,'source_document':rc.name},fields=['name']);ret_receipt=get_doc('Receipt',rr[0]['name']).submit().reload()
    ret_policy.reload().submit()
    prior_loss=new_doc('Loss Notification',**dict(intake,insurance_contract=ret_policy.name,external_reference='QA-PRIOR-LOSS')).insert()
    setup_wf('Return Premium','QA Return Premium')
    from decimal import Decimal
    from velora_nexsure import return_premium as return_module
    stop=today+timedelta(days=1)
    ret_args=dict(policy_contract=ret_policy.name,effective_date=stop,reason='QA cancellation instruction',cancellation_evidence='QA daily pro-rata cancellation entitlement',claims_review_evidence='QA pre-termination notification preserved',direct_business_evidence='QA no distribution or participation',tax_review_evidence='QA no VAT on original receipt',accounting_evidence='QA source-specific unapplied advance review',confirm_direct_untaxed_unapplied=1,liability_account=payable.name,payment_reference='QA-RP-001',evidence_reference='QA source refund evidence')
    # A policy with a successor cannot be terminated through this route.
    with pytest.raises(ValidationError,match='active successor'):
        new_doc('Return Premium',**dict(ret_args,policy_contract=contract.name,payment_reference='QA-RP-SHARED')).insert()
    # Additional actual ledger activity must not be mistaken for this policy's advance.
    extra_receipt=new_doc('Receipt',receipt_date=today,posting_date=today,purpose='Other Receipt',currency='NGN',exchange_rate=1,payment_method='Bank Transfer',bank_account=ba.name,external_reference='QA-RP-EXTRA',received_from='Synthetic unrelated advance',lines=[dict(account=advance_rp.name,entry_side='Credit',amount=100)]).insert().submit()
    with pytest.raises(ValidationError,match='Unattributed advance'):
        new_doc('Return Premium',**ret_args).insert()
    extra_receipt.cancel(reason='QA erroneous unrelated advance correction')
    alt_gl=new_doc('Account',account_code='QA-1001',account_name='QA Alternate Bank',account_group='QA-A',account_type='BANK',is_control_account=1,control_account_type='Bank').insert()
    alt_bank=new_doc('Bank Account',account_code='QA-BA2',account_name='QA Alternate Bank',gl_account=alt_gl.name,currency='NGN').insert()
    ret_args['bank_account']=alt_bank.name
    ret=new_doc('Return Premium',**ret_args).insert()
    assert ret.bank_account==alt_bank.name
    ret.reason='Unauthorised revision'
    with pytest.raises(ValidationError,match='immutable'):ret.save()
    ret.reload()
    from velora import printing
    from velora_nexsure.print_setup import FORMATS,install_formats
    install_formats();assert len(install_formats()['already_there'])==len(FORMATS)
    formats=printing.formats_for('Return Premium');assert len(formats)==5
    assert all('DRAFT / NON-OPERATIVE' in printing.render(fmt['id'],'Return Premium',ret.name) for fmt in formats)
    from velora.app_hubs import visible_app_hubs
    from velora.reporting.runner import can_run
    hubs=visible_app_hubs(registry,lambda d: has_permission(d,'read'),can_run)
    hub=next(h for h in hubs if h['id']=='ext-velora_nexsure-return-premium')
    assert len(hub['overview'])==5
    expected=Decimal('2903.23')
    assert ret.refund_amount==expected and ret.vat_adjustment==0 and ret.retained_commission==0 and ret.expired_days==1 and ret.unexpired_days==30
    with pytest.raises(ValidationError,match='active Return Premium'):
        new_doc('Return Premium',**dict(ret_args,payment_reference='QA-RP-002')).insert()
    with pytest.raises(ValidationError):ret.submit()
    approve(ret)
    with pytest.raises(ValidationError,match='actual effective date'):ret.submit()
    assert ret.reload().docstatus==0 and ret_policy.reload().docstatus==1
    # Advance the application clock to simulate a later business day, rather
    # than modifying the immutable policy's dates or posting history.
    monkeypatch.setattr(return_module,'today',lambda: stop)
    from velora_erp.finance import adapters
    with monkeypatch.context() as mp:
        def fail_return(source,adapter):raise ValidationError('QA forced return posting failure')
        mp.setattr(adapters,'post_source_document',fail_return)
        with pytest.raises(ValidationError,match='QA forced return posting failure'):ret.reload().submit()
    assert ret.reload().docstatus==0 and ret_policy.reload().coverage_status.startswith('Issued')
    assert get_account_balance(advance_rp.name,as_of=stop)==-9000
    ret.reload().submit();ret.reload();ret_policy.reload()
    assert ret.docstatus==1 and ret.posting_batch and ret_policy.docstatus==1 and ret_policy.coverage_status.startswith('Terminated from')
    assert ret_receipt.reload().docstatus==1 and prior_loss.reload().docstatus==0
    assert ret.outstanding_amount==expected and ret.paid_amount==0
    # Earlier return consumes only its own advance, not another policy's.
    from velora import db
    with db.transaction():
        return_module.reconcile_unapplied_advance(ret, receipt, coll)
        with pytest.raises(ValidationError,match="not wholly unapplied"):
            return_module.reconcile_unapplied_advance(ret, ret_receipt, rc)
    assert get_account_balance(advance_rp.name,as_of=stop)==-(Decimal('9000')-expected)
    assert get_account_balance(payable.name,as_of=stop)==-expected
    assert get_account_balance(bank.name,as_of=stop)==9000
    cn_args=dict(note_type='Return Premium Credit Note',policy_contract=ret_policy.name,transaction_date=stop,return_premium=ret.name,evidence_reference='QA issued return credit')
    cn=new_doc('Premium Note',**cn_args).insert()
    assert cn.amount==expected and cn.original_debit_note==ret_dn.name and cn.financial_reference==ret.posting_batch
    approve(cn).submit()
    assert 'RETURN PREMIUM CREDIT NOTE' in printing.render(fmt,'Premium Note',cn.name)
    assert get_account_balance(payable.name,as_of=stop)==-expected
    assert not get_list('Financial Posting Batch',filters={'source_doctype':'Premium Note'},fields=['name'])
    with pytest.raises(ValidationError,match='active premium note'):new_doc('Premium Note',**cn_args).insert()
    assert report_to_xlsx(run_report('Premium Note Register'))[:2]==b'PK'
    assert details('Return Premium Register')[0]['outstanding_amount']==expected
    from velora.document.document import get_aggregate
    totals=get_aggregate('Return Premium',['refund_amount','paid_amount','outstanding_amount'],{'docstatus':1})
    assert Decimal(str(totals['refund_amount']))==expected and totals['paid_amount']==0 and Decimal(str(totals['outstanding_amount']))==expected
    for name in ('Return Premium Register','Return Premium Settlement Summary'):
        assert report_to_xlsx(run_report(name))[:2]==b'PK'
    from velora import printing
    from velora_nexsure.print_setup import FORMATS,install_formats
    install_formats();assert len(install_formats()['already_there'])==len(FORMATS)
    for fmt in printing.formats_for('Return Premium'):
        html=printing.render(fmt['id'],'Return Premium',ret.name)
        assert ret.name in html and ret_policy.name in html and 'QA Profile' in html and 'DRAFT / NON-OPERATIVE' not in html
        assert printing.to_pdf(html).startswith(b'%PDF-')
    with session_as(Session('guest',frozenset({'Guest'}))):
        with pytest.raises(PermissionDenied):run_report('Return Premium Register')
        with pytest.raises(PermissionDenied):printing.render(fmt['id'],'Return Premium',ret.name)
        with pytest.raises(PermissionDenied):get_aggregate('Return Premium',['refund_amount'],{'docstatus':1})
    # A new reported loss on/after effective termination is blocked, but
    # a late report for an earlier covered day is still accepted.
    with pytest.raises(ValidationError,match='effective policy termination'):
        new_doc('Loss Notification',**dict(intake,insurance_contract=ret_policy.name,external_reference='QA-AFTER-TERM',loss_date=stop,notification_date=stop)).insert()
    from velora_nexsure import claims as claim_module
    class SimulatedDate(date):
        @classmethod
        def today(cls):return stop
    monkeypatch.setattr(claim_module,'date',SimulatedDate)
    late=new_doc('Loss Notification',**dict(intake,insurance_contract=ret_policy.name,external_reference='QA-LATE-PRIOR',loss_date=today,notification_date=stop)).insert()
    assert late.eligibility_status.startswith('Issued policy dates matched')
    with pytest.raises(ValidationError,match='return premium review or terminated'):
        new_doc('Policy Amendment',insurance_contract=ret_policy.name,change_type='Renewal',requested_effective_date=next_start,reason='QA blocked').insert()
    pay=payment_for(ret)
    pay.lines[0].amount=expected+1
    with pytest.raises(ValidationError):pay.save()
    pay.reload()
    with monkeypatch.context() as mp:
        def fail_payment(doc):raise ValidationError('QA forced refund payment failure')
        mp.setattr(return_module,'payment_posted',fail_payment)
        with pytest.raises(ValidationError,match='QA forced refund payment failure'):pay.submit()
    assert pay.reload().docstatus==0 and get_account_balance(payable.name,as_of=stop)==-expected
    assert get_account_balance(bank.name,as_of=stop)==9000
    assert ret.reload().outstanding_amount==expected and ret_policy.reload().coverage_status.startswith('Terminated')
    pay.reload().submit();pay.reload();ret.reload()
    assert ret.paid_amount==expected and ret.outstanding_amount==0 and ret.payment_status=='Posted'
    assert get_account_balance(payable.name,as_of=stop)==0
    assert get_account_balance(bank.name,as_of=stop)==Decimal('9000')
    assert get_account_balance(alt_gl.name,as_of=stop)==-expected
    pay.cancel(reason='QA erroneous refund posting correction')
    assert ret.reload().outstanding_amount==expected and ret.paid_amount==0 and ret_policy.reload().coverage_status.startswith('Terminated')
    assert get_account_balance(payable.name,as_of=stop)==-expected
    assert get_list('Posting Cancellation Log',filters={'source_doctype':'Payment','source_name':pay.name},fields=['name'])
    with pytest.raises((ValidationError,PermissionDenied)):ret.reload().cancel(reason='QA must retain approved termination')
    with pytest.raises(ValidationError):ret_receipt.cancel(reason='QA genuine receipt must remain')
    # Replacement of an erroneous cancelled payment must not reopen coverage.
    replacement=new_doc('Payment',payment_date=stop,posting_date=stop,purpose='Other Payment',currency='NGN',exchange_rate=1,payment_method='Bank Transfer',bank_account=alt_bank.name,source_doctype=ret.doctype,source_document=ret.name,external_reference=ret.payment_reference,beneficiary=ret.beneficiary,lines=[dict(account=payable.name,entry_side='Debit',amount=expected)]).insert().submit()
    assert ret.reload().erp_payment==replacement.name and ret.outstanding_amount==0
    # Admit a genuine earlier loss after termination and pay it from its own liability.
    from velora_nexsure import transaction_closure as closure_module
    monkeypatch.setattr(closure_module,'date',SimulatedDate)
    prior_claim=new_doc('Loss Claim',loss_notification=late.name,claimant_name=ret_policy.policyholder_name,claimed_amount=1100).insert()
    prior_assessment=new_doc('Claim Assessment',loss_claim=prior_claim.name,assessment_date=stop,assessor_name='QA adjuster',evidence_reference='QA prior loss',assessment_notes='Earlier loss covered',assessed_loss=1100).insert()
    admitted_after=new_doc('Claim Admission',**dict(adargs,claim_assessment=prior_assessment.name,transaction_date=stop,evidence_reference='QA genuine earlier loss after termination')).insert()
    approve(admitted_after).submit();assert admitted_after.reload().outstanding_amount==1000
    payout=new_doc('Claim Disbursement',**dict(disargs,claim_admission=admitted_after.name,transaction_date=stop,settlement_amount=1000,payment_reference='QA-RP-PRIOR-CLAIM')).insert()
    approve(payout).submit();payment_for(payout).submit()
    assert admitted_after.reload().outstanding_amount==0 and ret_policy.reload().coverage_status.startswith('Terminated')
    assert ret.reload().outstanding_amount==0 and get_account_balance(liability.name,as_of=stop)==0


def test_return_calculation_and_tax_components():
    from decimal import Decimal
    from velora_nexsure.return_premium import calculate_return
    # 360-day policy, exactly 180 days remain. Commission remains intact.
    kw=dict(inception='2026-01-01',expiry='2026-12-26',effective='2026-06-30',gross=10000000,retained_commission=1500000)
    r=calculate_return(**kw,basis='Net')
    assert r['total_days']==360 and r['unexpired_days']==180 and r['refund_amount']==Decimal('4250000') and r['retained_commission']==1500000
    assert calculate_return(**kw,basis='Gross')['refund_amount']==5000000
    r=calculate_return(**kw,basis='Net',original_taxable_base=10000000,original_vat=750000,taxable_return=4250000,tax_adjustment_authorised=True)
    assert r['vat_adjustment']==318750 and r['refund_amount']==4568750
    with pytest.raises(ValidationError):calculate_return(**kw,original_taxable_base=10000000,original_vat=750000,taxable_return=5000000)
    with pytest.raises(ValidationError):calculate_return(**kw,original_taxable_base=10000000,original_vat=750000,taxable_return=5000000,tax_adjustment_authorised=True,previous_vat_returned=500000)
    assert calculate_return(**kw,basis='Net',original_taxable_base=10000000,original_vat=750000,taxable_return=5000000,tax_adjustment_authorised=True)['vat_adjustment']==375000
    with pytest.raises(ValidationError):calculate_return(**kw,basis='Net',original_taxable_base=10000000,original_vat=750000,taxable_return=5000001,tax_adjustment_authorised=True)
    with pytest.raises(ValidationError):calculate_return(**dict(kw,retained_commission=20000000))
