from decimal import Decimal
import pytest
from velora import new_doc, get_doc, registry, Session, session_as
from velora.exceptions import PermissionDenied, ValidationError
from velora.app_hubs import visible_app_hubs
from velora.permissions import has_permission
from velora.reporting.runner import can_run, run_report
from test_foundation import site, academic, integrated_school, school


def test_native_visualisation_registration(academic):
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic
    with session_as(Session('admin',frozenset({'SchoolOne Administrator'}))):
        hub=next(h for h in visible_app_hubs(registry,lambda d:has_permission(d,'read'),can_run) if h['app']=='velora_schoolone')
        assert len(hub['overview'])==8
        assert {w['id'] for w in hub['overview']} >= {'admissions-status','attendance-status','published-reports','published-timetables'}
        assert len({r for group in hub['groups'] for r in group['reports']})==24
        assert next(w for w in hub['overview'] if w['id']=='published-reports')['submitted_only']
        assert not run_report('School Fee Settlement Position',{'school':a.name}).rows
        assert any('not installed' in n for n in run_report('School Fee Settlement Position',{'school':a.name}).notes)
    with session_as(Session('parent',frozenset({'SchoolOne Parent'}))):
        assert not any(h['app']=='velora_schoolone' for h in visible_app_hubs(registry,lambda d:has_permission(d,'read'),can_run))
        with pytest.raises(PermissionDenied):run_report('School Published Subject Performance',{'school':a.name})


def test_published_workload_and_scope(academic):
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic
    p=new_doc('Timetable Period',school=a.name,period_name='P1',sequence=1,start_time='08:00',end_time='09:00').insert()
    tt=new_doc('Class Timetable',class_section=sec.name,academic_term=t.name).insert()
    new_doc('Class Timetable Entry',class_timetable=tt.name,teacher=teacher.name,subject=sub.name,day_of_week='Monday',timetable_period=p.name).insert()
    filters={'school':a.name,'academic_term':t.name,'campus':c.name,'school_class':cl.name}
    assert not run_report('School Published Teacher Workload',filters).rows
    tt=get_doc('Class Timetable',tt.name);tt.save();tt.submit()
    rows=run_report('School Published Teacher Workload',filters).rows
    assert len(rows)==1 and rows[0].values['scheduled_slots']==1
    b=school('XYZ')
    with pytest.raises(ValidationError):run_report('School Published Teacher Workload',{'school':b.name,'academic_term':t.name})
    tt.cancel();assert not run_report('School Published Teacher Workload',filters).rows


def test_subject_performance_published_only(academic):
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic
    ca=new_doc('Assessment Type',school=a.name,type_name='CA').insert()
    gs=new_doc('Grading Scale',school=a.name,scale_name='Default',intervals=[dict(grade_letter='P',min_score=0,max_score=100)]).insert()
    plan=new_doc('Assessment Plan',**{'class':cl.name},subject=sub.name,academic_term=t.name,grading_scale=gs.name,components=[dict(assessment_type=ca.name,max_score=100,weight_percentage=100)]).insert()
    r=new_doc('Assessment Result',student=st.name,enrollment=e.name,assessment_plan=plan.name,components=[dict(assessment_type=ca.name,score_obtained=80)]).insert()
    card=new_doc('Report Card',student=st.name,enrollment=e.name,academic_term=t.name,subjects=[dict(subject=sub.name,assessment_result=r.name)]).insert()
    f={'school':a.name,'academic_term':t.name,'school_class':cl.name}
    assert not run_report('School Published Subject Performance',f).rows
    card.submit()
    result=run_report('School Published Subject Performance',f)
    assert len(result.rows)==1
    assert result.rows[0].values=={'academic_term':t.name,'school_class':cl.name,'subject':sub.name,'record_count':1,'average_score':Decimal('80.00')}
    card.cancel(reason='QA correction'); assert not run_report('School Published Subject Performance',f).rows


def test_fee_settlement_position_native_integrated(integrated_school):
    from velora import get_list
    a_data,ar,revenue,customer=integrated_school
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=a_data
    cat=new_doc('Fee Category',school=a.name,category_name='Tuition',is_recurring=1,erp_revenue_account=revenue.name).insert()
    fee=new_doc('Fee Structure',school=a.name,academic_session=s.name,school_grade=g.name,campus=c.name,items=[dict(fee_category=cat.name,term=t.name,amount=10000,is_mandatory=1)]).insert()
    sf=new_doc('Student Fee Structure',enrollment=e.name,fee_structure=fee.name,erp_customer_reference=customer.name).insert()
    b=new_doc('School Fee Bill',student_fee_structure=sf.name,academic_term=t.name,invoice_date='2026-09-01',due_date='2026-10-01',tax_review_reason='Synthetic QA reviewed no-tax scenario').insert()
    f={'school':a.name,'academic_session':s.name,'academic_term':t.name,'campus':c.name,'school_class':cl.name}
    name='School Fee Settlement Position'
    assert not run_report(name,f).rows
    b.submit();assert not run_report(name,f).rows
    invoice=get_doc('Sales Invoice',get_list('Sales Invoice',filters={'source_doctype':'School Fee Bill','source_document':b.name},fields=['name'])[0]['name']);invoice.submit()
    def check(settled,outstanding):
        rr=run_report(name,f)
        assert rr.currency=='NGN' and len(rr.rows)==1
        v=rr.rows[0].values
        assert v['invoice_count']==1 and v['invoiced']==10000 and v['settled']==settled and v['outstanding']==outstanding
    check(0,10000)
    with session_as(Session('school-only',frozenset({'SchoolOne Administrator'}))):
        with pytest.raises(PermissionDenied):run_report(name,f)
    cash=new_doc('Account',account_code='1000',account_name='School Bank',account_group='SCHASSET',account_type='BANK',is_control_account=1,control_account_type='Bank').insert()
    def pay(amount):return new_doc('Receipt',receipt_date='2026-09-02',posting_date='2026-09-02',purpose='Customer Receipt',currency='NGN',exchange_rate=1,payment_method='Cash',cash_account=cash.name,narration='QA receipt',lines=[dict(account=ar.name,entry_side='Credit',amount=amount,party_type='Customer',party=customer.name,invoice_reference=invoice.name,allocation_amount=amount)]).insert().submit()
    r1=pay(4000);check(4000,6000)
    r2=pay(6000);check(10000,0)
    r2.cancel(reason='QA cancellation');check(4000,6000)
    r1.cancel(reason='QA cancellation');check(0,10000)
    invoice=get_doc('Sales Invoice',invoice.name);invoice.cancel(reason='QA cancellation');assert not run_report(name,f).rows
