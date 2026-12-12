import pytest
import velora
from velora import new_doc, get_doc, get_list, Session, session_as
from velora.exceptions import ValidationError, PermissionDenied

@pytest.fixture
def site(tmp_path):
    velora.init(velora.configure(db_url=f'sqlite:///{tmp_path}/school.db',apps=['velora_schoolone'],developer_mode=True))
    velora.migrate()
    yield
    velora.shutdown()

def school(abbr):
    return new_doc('School',school_name=abbr,abbr=abbr,school_type='Primary',default_currency='NGN',country='Nigeria',time_zone='Africa/Lagos').insert()

def test_masters(site):
    a=school('abc'); assert a.name=='ABC'
    b=school('xyz')
    c=new_doc('Campus',school=a.name,campus_code='main',campus_name='Main').insert()
    assert c.campus_code=='MAIN'
    with pytest.raises(ValidationError):new_doc('Campus',school=a.name,campus_code='MAIN',campus_name='Other').insert()
    level=new_doc('School Level',school=a.name,level_name='Primary',sequence=1).insert()
    new_doc('School Grade',school=a.name,school_level=level.name,grade_name='Grade 1',sequence=1).insert()
    with pytest.raises(ValidationError):new_doc('School Grade',school=b.name,school_level=level.name,grade_name='Grade 1',sequence=1).insert()

def test_access(site):
    school('ABC')
    with session_as(Session('teacher',frozenset({'Teacher'}))):
        with pytest.raises(PermissionDenied):get_list('School')
    with session_as(Session('admin',frozenset({'SchoolOne Administrator'}))):
        assert get_doc('School','ABC').name=='ABC'
        new_doc('Campus',school='ABC',campus_code='A',campus_name='Main').insert()

def test_registry(site):
    from velora import registry
    assert all(registry.exists(n) for n in ('School','Campus','School Level','School Grade'))
    assert registry.exists('Student')
    assert not registry.get('School').get_field('default_company')

def test_academic_lifecycle(site):
    a=school('ABC'); b=school('XYZ')
    s=new_doc('Academic Session',school=a.name,session_name='2026/27',start_date='2026-09-01',end_date='2027-07-31',is_default=1).insert()
    with pytest.raises(ValidationError):new_doc('Academic Session',school=a.name,session_name='Overlap',start_date='2027-01-01',end_date='2027-09-30').insert()
    new_doc('Academic Term',academic_session=s.name,term_name='First',term_number=1,start_date='2026-09-01',end_date='2026-12-20').insert()
    with pytest.raises(ValidationError):new_doc('Academic Term',academic_session=s.name,term_name='Wrong',term_number=2,start_date='2026-08-01',end_date='2026-12-20').insert()
    g=new_doc('Guardian',school=a.name,first_name='Jane',last_name='Doe',phone='123').insert()
    c=new_doc('Campus',school=a.name,campus_code='MAIN',campus_name='Main').insert()
    l=new_doc('School Level',school=a.name,level_name='Primary',sequence=1).insert()
    grade=new_doc('School Grade',school=a.name,school_level=l.name,grade_name='Primary 1',sequence=1).insert()
    cl=new_doc('Class',school_grade=grade.name,academic_session=s.name,campus=c.name).insert()
    assert cl.school==a.name
    st=new_doc('Student',school=a.name,campus=c.name,admission_number='001',first_name='John',last_name='Doe',gender='Male',date_of_birth='2020-01-01',admission_date='2026-09-01',current_academic_session=s.name,current_class=cl.name,guardians=[dict(guardian=g.name,relationship='Mother',is_primary_contact=1)]).insert()
    assert st.full_name=='John Doe'
    assert st.guardians[0].get('guardian_name')=='Jane Doe'
    with session_as(Session('parent',frozenset({'Guardian'}))):
        with pytest.raises(PermissionDenied):get_doc('Student',st.name)
    ap=new_doc('Applicant',school=a.name,first_name='Amy',last_name='Doe',gender='Female',date_of_birth='2020-01-01').insert()
    app=new_doc('Admission Application',applicant=ap.name,academic_session=s.name,applying_for_grade=grade.name,application_date='2026-06-01').insert()
    assert app.school==a.name
    new_doc('Admission Offer',admission_application=app.name,offered_grade=grade.name,offer_date='2026-06-02').insert()

def test_scope_and_controller_registration(site):
    from velora import registry
    a=school('ABC')
    with pytest.raises(ValidationError):new_doc('School Level',school=a.name,level_name='University',sequence=1).insert()
    for n in ('Academic Session','Academic Term','School Settings','Guardian','Teacher','Class','Class Section','Student','Applicant','Admission Campaign','Admission Application','Admission Offer'):
        assert registry.controller_for(n).__module__=='velora_schoolone.lifecycle'

@pytest.fixture
def academic(site):
    a=school('ABC'); s=new_doc('Academic Session',school=a.name,session_name='2026/27',start_date='2026-09-01',end_date='2027-07-31').insert()
    t=new_doc('Academic Term',academic_session=s.name,term_name='First',term_number=1,start_date='2026-09-01',end_date='2026-12-20').insert()
    c=new_doc('Campus',school=a.name,campus_code='MAIN',campus_name='Main').insert()
    l=new_doc('School Level',school=a.name,level_name='Primary',sequence=1).insert()
    g=new_doc('School Grade',school=a.name,school_level=l.name,grade_name='Primary 1',sequence=1).insert()
    cl=new_doc('Class',school_grade=g.name,academic_session=s.name,campus=c.name,capacity=1).insert()
    sec=new_doc('Class Section',school_class=cl.name,section_name='A',capacity=1).insert()
    st=new_doc('Student',school=a.name,campus=c.name,admission_number='001',first_name='John',last_name='Doe',gender='Male',date_of_birth='2020-01-01',admission_date='2026-09-01').insert()
    e=new_doc('Student Enrollment',student=st.name,school_class=cl.name,class_section=sec.name,start_date='2026-09-01').insert()
    st=get_doc('Student',st.name)  # enrollment synchronizes the master; reload its new revision
    sub=new_doc('Subject',school=a.name,subject_code='MAT',subject_name='Mathematics',school_levels=[dict(school_level=l.name)]).insert()
    teacher=new_doc('Teacher',school=a.name,employee_name='Test Teacher',subjects=[dict(subject=sub.name)]).insert()
    return a,s,t,c,l,g,cl,sec,st,e,sub,teacher

def test_enrollment_attendance(academic):
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic
    with pytest.raises(ValidationError):new_doc('Student Enrollment',student=st.name,school_class=cl.name,start_date='2026-09-01').insert()
    kwargs=dict(student=st.name,enrollment=e.name,academic_term=t.name,attendance_date='2026-09-02',status='Present')
    r=new_doc('Student Attendance',**kwargs).insert();assert r.get('class')==cl.name
    with pytest.raises(ValidationError):new_doc('Student Attendance',**kwargs).insert()
    kwargs['attendance_date']='2027-01-02'
    with pytest.raises(ValidationError):new_doc('Student Attendance',**kwargs).insert()
    with pytest.raises(ValidationError):new_doc('Nursery Observation',enrollment=e.name,academic_term=t.name,observation_date='2026-09-02',teacher=teacher.name,development_area='Language',observation='Test').insert()

def test_timetable_conflict(academic):
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic
    period=new_doc('Timetable Period',school=a.name,period_name='P1',sequence=1,start_time='08:00',end_time='09:00').insert()
    tt=new_doc('Class Timetable',class_section=sec.name,academic_term=t.name).insert()
    kw=dict(class_timetable=tt.name,day_of_week='Monday',timetable_period=period.name,subject=sub.name,teacher=teacher.name,room='1')
    new_doc('Class Timetable Entry',**kw).insert()
    with pytest.raises(ValidationError):new_doc('Class Timetable Entry',**kw).insert()

def test_weighted_assessment(academic):
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic
    ca=new_doc('Assessment Type',school=a.name,type_name='CA').insert();ex=new_doc('Assessment Type',school=a.name,type_name='Exam').insert()
    gs=new_doc('Grading Scale',school=a.name,scale_name='Default',intervals=[dict(grade_letter='F',min_score=0,max_score=50),dict(grade_letter='P',min_score=50,max_score=100)]).insert()
    plan=new_doc('Assessment Plan',**{'class':cl.name},subject=sub.name,academic_term=t.name,grading_scale=gs.name,components=[dict(assessment_type=ca.name,max_score=30,weight_percentage=30),dict(assessment_type=ex.name,max_score=70,weight_percentage=70)]).insert()
    kw=dict(student=st.name,enrollment=e.name,assessment_plan=plan.name,components=[dict(assessment_type=ca.name,score_obtained=24),dict(assessment_type=ex.name,score_obtained=56)])
    r=new_doc('Assessment Result',**kw).insert();assert r.total_score==80 and r.grade=='P'
    card=new_doc('Report Card',student=st.name,enrollment=e.name,academic_term=t.name,subjects=[dict(subject=sub.name,assessment_result=r.name)]).insert();assert card.overall_average==80
    r.components[0].score_obtained=31
    with pytest.raises(ValidationError,match='Score outside allowed range'):r.save()

def test_learning_draft(academic):
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic
    bank=new_doc('Question Bank',school=a.name,bank_name='Math',subject=sub.name).insert()
    q=new_doc('Question',question_bank=bank.name,question_type='Multiple Choice',question_text='1+1?',marks=2,options=[dict(option_text='2',is_correct=1),dict(option_text='3',is_correct=0)]).insert()
    quiz=new_doc('Learning Quiz',title='Practice',subject=sub.name,questions=[dict(question=q.name,marks=999)]).insert();assert quiz.total_marks==2
    with session_as(Session('student',frozenset({'Student'}))):
        with pytest.raises(PermissionDenied):get_doc('Question',q.name)

def test_fee_preparation(academic):
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic
    tuition=new_doc('Fee Category',school=a.name,category_name='Tuition').insert()
    bus=new_doc('Fee Category',school=a.name,category_name='Transport').insert()
    fee=new_doc('Fee Structure',school=a.name,academic_session=s.name,school_grade=g.name,campus=c.name,items=[dict(fee_category=tuition.name,term=t.name,amount=10000,is_mandatory=1),dict(fee_category=bus.name,term=t.name,amount=2000,is_mandatory=0)]).insert()
    assert fee.total_amount==12000
    sf=new_doc('Student Fee Structure',enrollment=e.name,fee_structure=fee.name,subscriptions=[dict(academic_session=s.name,service_category=bus.name,is_opted_in=1,amount=1500)]).insert()
    new_doc('Fee Billing Schedule',academic_session=s.name,entries=[dict(academic_term=t.name,billing_date='2026-09-01')]).insert()
    b=new_doc('School Fee Bill',student_fee_structure=sf.name,academic_term=t.name,total_amount=1).insert()
    assert b.total_amount==11500 and len(b.items)==2
    with pytest.raises(ValidationError):new_doc('School Fee Bill',student_fee_structure=sf.name,academic_term=t.name).insert()
    sc=new_doc('Scholarship',school=a.name,academic_session=s.name,scholarship_name='Sibling',basis='Percentage',value=10).insert()
    fc=new_doc('Fee Concession',school_fee_bill=b.name,scholarship=sc.name,reason='Sibling').insert();assert fc.requested_amount==1150
    with pytest.raises(ValidationError):new_doc('Scholarship',school=a.name,academic_session=s.name,scholarship_name='Invalid',basis='Percentage',value=101).insert()
    new_doc('Payment Plan',school_fee_bill=b.name,installments=[dict(due_date='2026-09-01',amount=5000),dict(due_date='2026-10-01',amount=6500)]).insert()
    b.total_amount=5
    with pytest.raises(ValidationError):b.save()

def test_library_services(academic):
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic
    book=new_doc('Library Book',school=a.name,title='Mathematics').insert();copy=new_doc('Library Book Copy',library_book=book.name,barcode='001').insert()
    kw=dict(book_copy=copy.name,student=st.name,issue_date='2026-09-02',due_date='2026-09-10')
    loan=new_doc('Library Transaction',**kw).insert()
    with pytest.raises(ValidationError):new_doc('Library Transaction',**kw).insert()
    loan.return_date='2026-09-05';loan.save()
    new_doc('Library Transaction',**{**kw,'issue_date':'2026-09-06'}).insert()

def test_transport_boarding(academic):
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic
    r=new_doc('Transport Route',school=a.name,route_name='Route A',campus=c.name,capacity=1,stops=[dict(stop_name='A',sequence=1)]).insert()
    with pytest.raises(ValidationError):new_doc('Student Transport Assignment',enrollment=e.name,transport_route=r.name,pickup_stop_name='B',drop_stop_name='A').insert()
    new_doc('Student Transport Assignment',enrollment=e.name,transport_route=r.name,pickup_stop_name='A',drop_stop_name='A').insert()
    h=new_doc('Hostel',school=a.name,hostel_name='Main',campus=c.name).insert();room=new_doc('Hostel Room',hostel=h.name,room_number='1',capacity=1).insert()
    kw=dict(enrollment=e.name,hostel_room=room.name,check_in_date='2026-09-02')
    new_doc('Hostel Allocation',**kw).insert()
    with pytest.raises(ValidationError):new_doc('Hostel Allocation',**kw).insert()

def test_welfare_services(academic):
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic
    new_doc('Student Medical Profile',student=st.name,allergies='Synthetic example').insert()
    new_doc('Clinic Visit',student=st.name,visit_date='2026-09-02',reason='Synthetic example').insert()
    cat=new_doc('Discipline Category',school=a.name,category_name='Test').insert()
    new_doc('Disciplinary Incident',student=st.name,discipline_category=cat.name,incident_date='2026-09-02',description='Synthetic example').insert()
    activity=new_doc('School Activity',school=a.name,activity_name='Sports',activity_date='2026-09-02',campus=c.name).insert()
    new_doc('Activity Participation',school_activity=activity.name,student=st.name).insert()
    p=new_doc('Meal Plan',academic_term=t.name,plan_name='Lunch',description='Test').insert()
    new_doc('Student Meal Enrollment',enrollment=e.name,meal_plan=p.name).insert()
    with session_as(Session('guardian',frozenset({'Guardian'}))):
        with pytest.raises(PermissionDenied):get_list('Student Medical Profile')

def test_portal_identity_and_revocation(academic):
    from velora.portal import create_portal_user, authenticate, resolve_token
    from velora_schoolone.self_service import overview
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic
    parent=new_doc('Guardian',school=a.name,first_name='Test',last_name='Parent',phone='123').insert()
    st.set('guardians',[dict(guardian=parent.name,relationship='Mother')]);st.save()
    account=create_portal_user('parent@example.test','Test Parent','sample-password-123',roles=['SchoolOne Parent'])
    other=create_portal_user('other@example.test','Other Parent','sample-password-123',roles=['SchoolOne Parent'])
    grant=new_doc('School Portal Access',school=a.name,portal_user_id=account['id'],portal_role='Parent',student=st.name,guardian=parent.name,enabled=1).insert()
    user=resolve_token(authenticate('parent@example.test','sample-password-123')['token'])
    with session_as(Session(user['email'],frozenset(user['roles']))):
        assert overview(user,{})['profiles']==[dict(role='Parent',school=a.school_name,display_name=st.full_name)]
        with pytest.raises(PermissionDenied):overview(user,{'student':st.name})
        with pytest.raises(PermissionDenied):get_doc('Student',st.name)
    assert overview(other,{})=={'profiles':[]}
    grant.enabled=0;grant.save();assert overview(user,{})=={'profiles':[]}
    grant.enabled=1;grant.save()
    st.set('guardians',[]);st.save();assert overview(user,{})=={'profiles':[]}
    stranger=new_doc('Guardian',school=a.name,first_name='Other',last_name='Guardian',phone='456').insert()
    with pytest.raises(ValidationError):new_doc('School Portal Access',school=a.name,portal_user_id=other['id'],portal_role='Parent',student=st.name,guardian=stranger.name,enabled=1).insert()

def test_portal_teacher_student_applicant(academic):
    from velora.portal import create_portal_user
    from velora_schoolone.self_service import overview
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic
    applicant=new_doc('Applicant',school=a.name,first_name='Amy',last_name='Doe',gender='Female',date_of_birth='2020-01-01').insert()
    for role,field,obj in [('Student','student',st),('Teacher','teacher',teacher),('Applicant','applicant',applicant)]:
        user=create_portal_user(role.lower()+'@example.test','Test '+role,'sample-password-123',roles=['SchoolOne '+role])
        new_doc('School Portal Access',school=a.name,portal_user_id=user['id'],portal_role=role,enabled=1,**{field:obj.name}).insert()
        assert overview(user,{})['profiles'][0]['role']==role
        assert overview({**user,'roles':['SchoolOne Parent']},{})=={'profiles':[]}

def test_school_reports_excel(academic):
    from velora.reporting.runner import run_report
    from velora.reporting.excel import report_to_xlsx
    from openpyxl import load_workbook
    from io import BytesIO
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic
    b=school('XYZ')
    with session_as(Session('admin',frozenset({'SchoolOne Administrator'}))):
        names=[r.name for r in velora.registry.reports() if r.name.startswith('School ')]
        assert len(names)==24
        for name in names:
            result=run_report(name,{'school':a.name, **({'as_of':'2026-12-05'} if name=='School Enrollment Integrity' else {})})
            assert load_workbook(BytesIO(report_to_xlsx(result))).active.max_row>0
        result=run_report('School Enrollment Register Summary',{'school':a.name,'academic_session':s.name})
        assert any(cl.name in r.values.values() for r in result.rows)
        empty=run_report('School Enrollment Register Summary',{'school':b.name})
        assert not any(cl.name in r.values.values() for r in empty.rows)
        with pytest.raises(ValidationError):run_report('School Enrollment Register Summary',{})
    with session_as(Session('parent',frozenset({'SchoolOne Parent'}))):
        with pytest.raises(PermissionDenied):run_report('School Enrollment Register Summary',{'school':a.name})

def test_native_portal_resource_http(academic):
    from velora.api import create_app
    from fastapi.testclient import TestClient
    from velora.portal import create_portal_user
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic
    user=create_portal_user('pupil@example.test','Test Pupil','sample-password-123',roles=['SchoolOne Student'])
    new_doc('School Portal Access',school=a.name,portal_user_id=user['id'],portal_role='Student',student=st.name,enabled=1).insert()
    client=TestClient(create_app(auto_init=False))
    assert client.get('/api/portal/resources/schoolone.overview').status_code in (401,403)
    login=client.post('/api/portal/auth/login',json={'email':'pupil@example.test','password':'sample-password-123'})
    assert login.status_code==200,login.text
    response=client.get('/api/portal/resources/schoolone.overview')
    assert response.status_code==200,response.text
    assert response.json()['data']['profiles'][0]['display_name']==st.full_name
    assert client.get('/api/portal/resources/schoolone.overview',params={'params':'{"student":"x"}'}).status_code in (401,403)

def test_mobile_portal_shell(site):
    from velora.api import create_app
    from fastapi.testclient import TestClient
    r=TestClient(create_app(auto_init=False)).get('/schoolone/portal')
    assert r.status_code==200
    assert 'no-store' in r.headers['Cache-Control'] and "frame-ancestors 'none'" in r.headers['Content-Security-Policy']
    assert 'viewport' in r.text and 'schoolone.overview' in r.text
    assert 'localStorage' not in r.text and 'sessionStorage' not in r.text

def test_recurring_draft_billing_scheduler(academic):
    from datetime import date
    from velora_schoolone.billing_automation import evaluate,generate_daily
    from velora.reporting.runner import run_report
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic
    settings=new_doc('School Settings',school=a.name,default_academic_session=s.name,current_term=t.name).insert()
    tuition=new_doc('Fee Category',school=a.name,category_name='Tuition',is_recurring=1).insert()
    fee=new_doc('Fee Structure',school=a.name,academic_session=s.name,school_grade=g.name,campus=c.name,items=[dict(fee_category=tuition.name,term=t.name,amount=10000,is_mandatory=1)]).insert()
    sf=new_doc('Student Fee Structure',enrollment=e.name,fee_structure=fee.name).insert()
    new_doc('Fee Billing Schedule',academic_session=s.name,entries=[dict(academic_term=t.name,billing_date='2026-09-01')]).insert()
    day=date(2026,9,1)
    assert evaluate(a.name,day,create=True)[0]['status']=='Ready: automation disabled'
    assert not get_list('School Fee Bill')
    settings.enable_recurring_draft_billing=1;settings.save()
    assert evaluate(a.name,date(2026,8,31),create=True)==[]
    with session_as(Session('admin',frozenset({'SchoolOne Administrator'}))):
        assert evaluate(a.name,day)[0]['status']=='Ready'
        with pytest.raises(ValidationError):evaluate(a.name,day,create=True)
    assert evaluate(a.name,day,create=True)[0]['status']=='Draft created'
    assert evaluate(a.name,day,create=True)[0]['status']=='Already billed'
    bills=get_list('School Fee Bill',fields=['total_amount','status']);assert bills==[{'total_amount':10000,'status':'Draft'}]
    report=run_report('School Draft Billing Readiness',{'school':a.name,'as_of':day.isoformat()});assert any(r.values.get('status')=='Already billed' for r in report.rows)
    assert 'velora_schoolone.billing_automation.generate_daily' in velora.registry.scheduler_tasks('daily')
    generate_daily()
    assert len(get_list('School Fee Bill'))==1

def test_scheduler_manual_review_and_native_dispatch(academic,monkeypatch):
    from datetime import datetime,date
    from velora_schoolone import billing_automation as auto
    from velora.scheduler import run_due
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic
    new_doc('School Settings',school=a.name,default_academic_session=s.name,current_term=t.name,enable_recurring_draft_billing=1).insert()
    tuition=new_doc('Fee Category',school=a.name,category_name='Tuition',is_recurring=0).insert()
    fee=new_doc('Fee Structure',school=a.name,academic_session=s.name,school_grade=g.name,campus=c.name,items=[dict(fee_category=tuition.name,term=t.name,amount=10000,is_mandatory=1)]).insert()
    new_doc('Student Fee Structure',enrollment=e.name,fee_structure=fee.name).insert()
    new_doc('Fee Billing Schedule',academic_session=s.name,entries=[dict(academic_term=t.name,billing_date='2026-09-01')]).insert()
    class Clock:
        @staticmethod
        def now(tz):return datetime(2026,9,2,12,0,tzinfo=tz)
    monkeypatch.setattr(auto,'datetime',Clock)
    result=run_due(now=datetime(2026,9,2,12,0));assert any(r['task'].endswith('generate_daily') and r['ok'] for r in result),result
    assert auto.evaluate(a.name,date(2026,9,2))[0]['status']=='Review: one-off charge present'
    assert not get_list('School Fee Bill')
    tuition.is_recurring=1;tuition.save()
    result=run_due(now=datetime(2026,9,3,12,0));assert any(r['task'].endswith('generate_daily') and r['ok'] for r in result),result
    assert len(get_list('School Fee Bill'))==1

def test_attendance_portal_opt_in_isolation_and_revocation(academic):
    from velora.portal import create_portal_user
    from velora_schoolone.self_service import overview
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic
    new_doc('Student Attendance',student=st.name,enrollment=e.name,academic_term=t.name,attendance_date='2026-09-02',status='Present',remarks='private').insert()
    account=create_portal_user('attend@example.test','Pupil','sample-password-123',roles=['SchoolOne Student'])
    grant=new_doc('School Portal Access',school=a.name,portal_user_id=account['id'],portal_role='Student',student=st.name,enabled=1).insert()
    assert 'attendance' not in overview(account,{})['profiles'][0]
    grant.allow_attendance=1;grant.save()
    assert overview(account,{})['profiles'][0]['attendance']==[{'date':'2026-09-02','status':'Present','period':'Daily'}]
    other=create_portal_user('noaccess@example.test','Other','sample-password-123',roles=['SchoolOne Student'])
    assert overview(other,{})=={'profiles':[]}
    grant.enabled=0;grant.save();assert overview(account,{})=={'profiles':[]}

def test_historical_library_and_boarding_date_integrity(academic):
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic
    book=new_doc('Library Book',school=a.name,title='History').insert()
    copy=new_doc('Library Book Copy',library_book=book.name,barcode='historical').insert()
    kw=dict(book_copy=copy.name,student=st.name,issue_date='2026-09-02',due_date='2026-09-10',return_date='2026-09-08')
    new_doc('Library Transaction',**kw).insert()
    with pytest.raises(ValidationError,match='already on loan'):
        new_doc('Library Transaction',**{**kw,'issue_date':'2026-09-05','return_date':'2026-09-07'}).insert()
    new_doc('Library Transaction',**{**kw,'issue_date':'2026-09-09','return_date':'2026-09-10'}).insert()
    hostel=new_doc('Hostel',school=a.name,hostel_name='Main',campus=c.name).insert()
    room=new_doc('Hostel Room',hostel=hostel.name,room_number='1',capacity=1).insert()
    with pytest.raises(ValidationError,match='Date outside'):
        new_doc('Hostel Allocation',enrollment=e.name,hostel_room=room.name,check_in_date='2026-09-02',check_out_date='2027-08-01').insert()

def test_offer_cannot_predate_application(academic):
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic
    applicant=new_doc('Applicant',school=a.name,first_name='Amy',last_name='Doe',gender='Female',date_of_birth='2020-01-01').insert()
    application=new_doc('Admission Application',applicant=applicant.name,academic_session=s.name,applying_for_grade=g.name,application_date='2026-06-01').insert()
    with pytest.raises(ValidationError,match='Offer predates'):
        new_doc('Admission Offer',admission_application=application.name,offered_grade=g.name,offer_date='2026-05-31').insert()

def test_closure_enrollment_campus_and_admission(academic):
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic
    c2=new_doc('Campus',school=a.name,campus_code='OTHER',campus_name='Other').insert()
    cl2=new_doc('Class',school_grade=g.name,academic_session=s.name,campus=c2.name).insert()
    st2=new_doc('Student',school=a.name,campus=c.name,admission_number='002',first_name='Ada',last_name='Doe',gender='Female',date_of_birth='2020-01-01',admission_date='2026-10-01').insert()
    with pytest.raises(ValidationError,match='campus must match'):new_doc('Student Enrollment',student=st2.name,school_class=cl2.name,start_date='2026-10-01').insert()
    with pytest.raises(ValidationError,match='predates admission'):new_doc('Student Enrollment',student=st2.name,school_class=cl.name,start_date='2026-09-01').insert()

def test_closure_assessment_plan_freeze(academic):
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic
    ca=new_doc('Assessment Type',school=a.name,type_name='CA').insert()
    gs=new_doc('Grading Scale',school=a.name,scale_name='Default',intervals=[dict(grade_letter='P',min_score=0,max_score=100)]).insert()
    plan=new_doc('Assessment Plan',**{'class':cl.name},subject=sub.name,academic_term=t.name,grading_scale=gs.name,components=[dict(assessment_type=ca.name,max_score=100,weight_percentage=100)]).insert()
    new_doc('Assessment Result',student=st.name,enrollment=e.name,assessment_plan=plan.name,components=[dict(assessment_type=ca.name,score_obtained=80)]).insert()
    plan.components[0].max_score=200
    with pytest.raises(ValidationError,match='cannot be edited'):plan.save()

def test_closure_inactive_student_billing(academic):
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic
    cat=new_doc('Fee Category',school=a.name,category_name='Tuition').insert()
    fee=new_doc('Fee Structure',school=a.name,academic_session=s.name,school_grade=g.name,campus=c.name,items=[dict(fee_category=cat.name,term=t.name,amount=10000,is_mandatory=1)]).insert()
    sf=new_doc('Student Fee Structure',enrollment=e.name,fee_structure=fee.name).insert()
    st.status='Withdrawn';st.save()
    with pytest.raises(ValidationError,match='active student'):new_doc('School Fee Bill',student_fee_structure=sf.name,academic_term=t.name).insert()

def test_report_publication_cancellation_and_portal(academic):
    from velora.portal import create_portal_user
    from velora_schoolone.self_service import overview
    from velora.exceptions import DocStatusError
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic
    ca=new_doc('Assessment Type',school=a.name,type_name='CA').insert()
    gs=new_doc('Grading Scale',school=a.name,scale_name='Default',intervals=[dict(grade_letter='P',min_score=0,max_score=100)]).insert()
    plan=new_doc('Assessment Plan',**{'class':cl.name},subject=sub.name,academic_term=t.name,grading_scale=gs.name,components=[dict(assessment_type=ca.name,max_score=100,weight_percentage=100)]).insert()
    r=new_doc('Assessment Result',student=st.name,enrollment=e.name,assessment_plan=plan.name,components=[dict(assessment_type=ca.name,score_obtained=80)]).insert()
    card=new_doc('Report Card',student=st.name,enrollment=e.name,academic_term=t.name).insert()
    with pytest.raises(ValidationError,match='every configured subject'):card.submit()
    card=get_doc('Report Card',card.name);card.append('subjects',dict(subject=sub.name,assessment_result=r.name));card.save()
    account=create_portal_user('results@example.test','Pupil','sample-password-123',roles=['SchoolOne Student'])
    grant=new_doc('School Portal Access',school=a.name,portal_user_id=account['id'],portal_role='Student',student=st.name,enabled=1,allow_results=1).insert()
    assert overview(account,{})['profiles'][0]['results']==[]
    card.submit();assert card.docstatus==1 and card.status=='Published'
    from velora.reporting.runner import run_report
    published=run_report('School Published Academic Results',{'school':a.name,'academic_term':t.name})
    assert len(published.rows)==1 and published.rows[0].values['score']==80
    assert overview(account,{})['profiles'][0]['results'][0]['subjects']==[{'subject':'Mathematics','score':80,'grade':'P'}]
    other=create_portal_user('otherresults@example.test','Other','sample-password-123',roles=['SchoolOne Student'])
    assert overview(other,{})=={'profiles':[]}
    r.components[0].score_obtained=70
    with pytest.raises(ValidationError,match='published report card'):r.save()
    gs.intervals[0].grade_letter='A'
    with pytest.raises(ValidationError,match='Grading scale cannot'):gs.save()
    with pytest.raises(DocStatusError):card.save()
    card=get_doc('Report Card',card.name);card.cancel(reason='Correction');assert card.status=='Cancelled'
    assert run_report('School Published Academic Results',{'school':a.name}).rows==[]
    assert overview(account,{})['profiles'][0]['results']==[]
    r=get_doc('Assessment Result',r.name);r.components[0].score_obtained=70;r.save()
    replacement=new_doc('Report Card',student=st.name,enrollment=e.name,academic_term=t.name,subjects=[dict(subject=sub.name,assessment_result=r.name)]).insert();replacement.submit()
    assert overview(account,{})['profiles'][0]['results'][0]['average']==70
    grant.enabled=0;grant.save();assert overview(account,{})=={'profiles':[]}

def test_partial_term_billing_rejected(academic):
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic
    cl2=new_doc('Class Section',school_class=cl.name,section_name='B').insert()
    cl.capacity=2;cl.save()
    student=new_doc('Student',school=a.name,campus=c.name,admission_number='002',first_name='Ada',last_name='Doe',gender='Female',date_of_birth='2020-01-01',admission_date='2026-10-01').insert()
    en=new_doc('Student Enrollment',student=student.name,school_class=cl.name,class_section=cl2.name,start_date='2026-10-01').insert()
    cat=new_doc('Fee Category',school=a.name,category_name='Tuition').insert()
    fee=new_doc('Fee Structure',school=a.name,academic_session=s.name,school_grade=g.name,campus=c.name,items=[dict(fee_category=cat.name,term=t.name,amount=10000,is_mandatory=1)]).insert()
    sf=new_doc('Student Fee Structure',enrollment=en.name,fee_structure=fee.name).insert()
    with pytest.raises(ValidationError,match='Partial-term billing'):new_doc('School Fee Bill',student_fee_structure=sf.name,academic_term=t.name).insert()

def test_configurable_report_card_workflow(academic):
    from velora import workflows
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic
    ca=new_doc('Assessment Type',school=a.name,type_name='CA').insert()
    gs=new_doc('Grading Scale',school=a.name,scale_name='Default',intervals=[dict(grade_letter='P',min_score=0,max_score=100)]).insert()
    plan=new_doc('Assessment Plan',**{'class':cl.name},subject=sub.name,academic_term=t.name,grading_scale=gs.name,components=[dict(assessment_type=ca.name,max_score=100,weight_percentage=100)]).insert()
    r=new_doc('Assessment Result',student=st.name,enrollment=e.name,assessment_plan=plan.name,components=[dict(assessment_type=ca.name,score_obtained=80)]).insert()
    workflows.save_definition(dict(name='QA Report Review',doctype='Report Card',initial_state='Review',state_field='approval_state',states=[dict(name='Review'),dict(name='Cleared',allows_submit=True,locks_content=True)],transitions=[dict(action='Clear',from_state='Review',to_state='Cleared',roles=['SchoolOne Administrator'])]))
    card=new_doc('Report Card',student=st.name,enrollment=e.name,academic_term=t.name,subjects=[dict(subject=sub.name,assessment_result=r.name)]).insert()
    with pytest.raises(ValidationError):card.submit()
    card=get_doc('Report Card',card.name);card.approval_state='Cleared'
    with pytest.raises(ValidationError):card.submit()
    card=get_doc('Report Card',card.name)
    instance=workflows.document_workflow('Report Card',card.name)
    assert instance['state']=='Review'
    workflows.act(instance['instance_id'],'Clear')
    card=get_doc('Report Card',card.name);card.submit();assert card.docstatus==1

@pytest.fixture
def integrated_school(tmp_path,monkeypatch):
    pytest.importorskip('velora_erp');pytest.importorskip('velora_projectone')
    monkeypatch.setenv('VELORA_CHART','blank')
    from velora_erp.setup import after_install
    velora.init(velora.configure(db_url=f'sqlite:///{tmp_path}/erp-school.db',apps=['velora_projectone','velora_erp','velora_schoolone'],developer_mode=True));velora.migrate();after_install()
    from velora_schoolone.setup import ensure_roles
    ensure_roles()
    new_doc('Financial Year',year_name='FY-2026',start_date='2026-01-01',end_date='2026-12-31',status='Open',is_current=1).insert()
    new_doc('Financial Period',period_name='FY-2026-P01',financial_year='FY-2026',period_number=1,start_date='2026-01-01',end_date='2026-12-31',status='Open').insert()
    for code,root in [('SCHASSET','Asset'),('SCHINCOME','Income')]:new_doc('Account Group',group_code=code,group_name=code,root_type=root,is_group=0).insert()
    ar=new_doc('Account',account_code='1100',account_name='School Receivables',account_group='SCHASSET',account_type='RECEIVABLE',is_control_account=1,control_account_type='Receivables',requires_party=1).insert()
    revenue=new_doc('Account',account_code='4000',account_name='School Fees Revenue',account_group='SCHINCOME',account_type='REVENUE').insert()
    new_doc('Customer Group',group_code='SCHCG',group_name='School Payers',is_group=0).insert()
    customer=new_doc('Customer',customer_code='SCH-C001',customer_name='QA Parent',customer_group='SCHCG',customer_type='Individual',control_account=ar.name).insert()
    try:yield academic.__wrapped__(None),ar,revenue,customer
    finally:velora.shutdown()

def test_native_school_fee_invoice_receipt_cancellation(integrated_school):
    from decimal import Decimal
    from velora_erp.finance.engine import get_account_balance
    academic_data,ar,revenue,customer=integrated_school
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic_data
    cat=new_doc('Fee Category',school=a.name,category_name='Tuition',is_recurring=1,erp_revenue_account=revenue.name).insert()
    fee=new_doc('Fee Structure',school=a.name,academic_session=s.name,school_grade=g.name,campus=c.name,items=[dict(fee_category=cat.name,term=t.name,amount=10000,is_mandatory=1)]).insert()
    sf=new_doc('Student Fee Structure',enrollment=e.name,fee_structure=fee.name,erp_customer_reference=customer.name).insert()
    b=new_doc('School Fee Bill',student_fee_structure=sf.name,academic_term=t.name).insert()
    with pytest.raises(ValidationError):b.submit()
    b=get_doc('School Fee Bill',b.name);b.invoice_date='2026-09-01';b.due_date='2026-10-01';b.tax_review_reason='Synthetic QA reviewed no-tax scenario';b.save()
    from velora.exceptions import PermissionDenied
    with session_as(Session('school-only',frozenset({'SchoolOne Administrator'}))):
        with pytest.raises(PermissionDenied):get_doc('School Fee Bill',b.name).submit()
    b=get_doc('School Fee Bill',b.name);b.submit()
    invoices=get_list('Sales Invoice',filters={'source_doctype':'School Fee Bill','source_document':b.name},fields=['name','docstatus']);assert len(invoices)==1 and invoices[0]['docstatus']==0
    assert get_account_balance(ar.name)==0 and get_account_balance(revenue.name)==0
    inv=get_doc('Sales Invoice',invoices[0]['name']);assert inv.net_amount==10000 and inv.party==customer.name
    inv.lines[0].rate=9000
    with pytest.raises(ValidationError):inv.save()
    inv=get_doc('Sales Invoice',inv.name);inv.source_doctype=None;inv.source_document=None
    with pytest.raises(ValidationError):inv.save()
    with pytest.raises(ValidationError):b.cancel(reason='QA active invoice')
    inv=get_doc('Sales Invoice',inv.name);inv.submit();assert get_account_balance(ar.name)==Decimal('10000') and get_account_balance(revenue.name)==Decimal('-10000')
    cash=new_doc('Account',account_code='1000',account_name='School Bank',account_group='SCHASSET',account_type='BANK',is_control_account=1,control_account_type='Bank').insert()
    receipt=new_doc('Receipt',receipt_date='2026-09-02',posting_date='2026-09-02',purpose='Customer Receipt',currency='NGN',exchange_rate=1,payment_method='Cash',cash_account=cash.name,narration='QA receipt',lines=[dict(account=ar.name,entry_side='Credit',amount=4000,party_type='Customer',party=customer.name,invoice_reference=inv.name,allocation_amount=4000)]).insert().submit()
    assert get_account_balance(ar.name)==6000 and get_account_balance(cash.name)==4000
    receipt.cancel(reason='QA receipt reversal');assert get_account_balance(ar.name)==10000 and get_account_balance(cash.name)==0
    inv=get_doc('Sales Invoice',inv.name);inv.cancel(reason='QA billing cancellation');assert get_account_balance(ar.name)==0 and get_account_balance(revenue.name)==0
    b=get_doc('School Fee Bill',b.name);b.cancel(reason='QA cancel bill');assert b.status=='Cancelled'

    from datetime import date
    from velora_schoolone.billing_automation import evaluate
    new_doc('School Settings',school=a.name,default_academic_session=s.name,current_term=t.name,enable_recurring_draft_billing=1).insert()
    new_doc('Fee Billing Schedule',academic_session=s.name,entries=[dict(academic_term=t.name,billing_date='2026-09-01')]).insert()
    assert evaluate(a.name,date(2026,9,2),create=True)[0]['status']=='Review: cancelled bill'
    assert len(get_list('School Fee Bill',filters={'student_fee_structure':sf.name}))==1

def test_approved_concession_net_erp_invoice(integrated_school):
    from decimal import Decimal
    from velora_erp.finance.engine import get_account_balance
    from velora import workflows
    academic_data,ar,revenue,customer=integrated_school
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic_data
    cats=[new_doc('Fee Category',school=a.name,category_name=n,is_recurring=1,erp_revenue_account=revenue.name).insert() for n in ('Tuition','Books')]
    fee=new_doc('Fee Structure',school=a.name,academic_session=s.name,school_grade=g.name,campus=c.name,items=[dict(fee_category=cat.name,term=t.name,amount=amt,is_mandatory=1) for cat,amt in zip(cats,[8000,2000])]).insert()
    sf=new_doc('Student Fee Structure',enrollment=e.name,fee_structure=fee.name,erp_customer_reference=customer.name).insert()
    b=new_doc('School Fee Bill',student_fee_structure=sf.name,academic_term=t.name,invoice_date='2026-09-01',due_date='2026-10-01',tax_review_reason='Synthetic reviewed no-tax scenario').insert()
    sc=new_doc('Scholarship',school=a.name,academic_session=s.name,scholarship_name='Test',basis='Fixed Amount',value=1234.57).insert()
    workflows.save_definition(dict(name='QA Concession Review',doctype='Fee Concession',initial_state='Review',state_field='approval_state',states=[dict(name='Review'),dict(name='Cleared',allows_submit=True,locks_content=True)],transitions=[dict(action='Clear',from_state='Review',to_state='Cleared',roles=['SchoolOne Administrator'])]))
    fc=new_doc('Fee Concession',school_fee_bill=b.name,scholarship=sc.name,reason='QA').insert()
    with pytest.raises(ValidationError):b.submit()
    with pytest.raises(ValidationError):fc.submit()
    fc=get_doc('Fee Concession',fc.name);instance=workflows.document_workflow('Fee Concession',fc.name);workflows.act(instance['instance_id'],'Clear')
    fc=get_doc('Fee Concession',fc.name);fc.submit();assert fc.status=='Approved'
    b=get_doc('School Fee Bill',b.name)
    with pytest.raises(ValidationError,match='review approved concession'):b.submit()
    b=get_doc('School Fee Bill',b.name);b.save()
    assert b.total_amount==10000 and Decimal(str(b.net_amount))==Decimal('8765.43')
    assert sum(Decimal(str(r.concession_amount)) for r in b.items)==Decimal('1234.57')
    with pytest.raises(ValidationError):new_doc('Payment Plan',school_fee_bill=b.name,installments=[dict(due_date='2026-10-01',amount=10000)]).insert()
    new_doc('Payment Plan',school_fee_bill=b.name,installments=[dict(due_date='2026-10-01',amount=8765.43)]).insert()
    b.submit()
    inv=get_doc('Sales Invoice',get_list('Sales Invoice',filters={'source_doctype':'School Fee Bill','source_document':b.name},fields=['name'])[0]['name'])
    assert Decimal(str(inv.grand_total))==Decimal('8765.43')
    inv.submit();assert get_account_balance(ar.name)==Decimal('8765.43') and get_account_balance(revenue.name)==Decimal('-8765.43')
    with pytest.raises(ValidationError):fc.cancel(reason='QA')
    inv.cancel(reason='QA');fc=get_doc('Fee Concession',fc.name);fc.cancel(reason='QA');b=get_doc('School Fee Bill',b.name);b.cancel(reason='QA')
    assert get_account_balance(ar.name)==0 and get_account_balance(revenue.name)==0

def test_native_admission_conversion_atomic(academic):
    from velora import workflows
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic
    guardian=new_doc('Guardian',school=a.name,first_name='QA',last_name='Parent',phone='000').insert()
    applicant=new_doc('Applicant',school=a.name,first_name='QA',last_name='Pupil',gender='Female',date_of_birth='2020-01-01',guardians=[dict(guardian=guardian.name,relationship='Mother',is_primary_contact=1,authorized_pickup=1)]).insert()
    app=new_doc('Admission Application',applicant=applicant.name,academic_session=s.name,applying_for_grade=g.name,application_date='2026-06-01',checklist=[dict(item='Birth record',status='Pending')]).insert()
    workflows.save_definition(dict(name='QA Admission Review',doctype='Admission Offer',initial_state='Review',state_field='approval_state',states=[dict(name='Review'),dict(name='Cleared',allows_submit=True,locks_content=True)],transitions=[dict(action='Clear',from_state='Review',to_state='Cleared',roles=['SchoolOne Administrator'])]))
    offer=new_doc('Admission Offer',admission_application=app.name,offered_grade=g.name,offered_campus=c.name,offered_class=cl.name,offered_section=sec.name,offer_date='2026-06-02',acceptance_date='2026-06-03',acceptance_evidence='Synthetic guardian acceptance',enrollment_start_date='2026-09-01',admission_number='002').insert()
    with pytest.raises(ValidationError):offer.submit()
    offer=get_doc('Admission Offer',offer.name);instance=workflows.document_workflow('Admission Offer',offer.name);workflows.act(instance['instance_id'],'Clear')
    offer=get_doc('Admission Offer',offer.name)
    with pytest.raises(ValidationError,match='checklist'):offer.submit()
    app.checklist[0].status='Verified';app.save()
    offer=get_doc('Admission Offer',offer.name)
    with pytest.raises(ValidationError,match='capacity'):offer.submit()
    assert not get_list('Student',filters={'source_applicant':applicant.name})
    assert get_doc('Admission Offer',offer.name).docstatus==0 and get_doc('Admission Application',app.name).status=='Draft'
    cl.capacity=2;cl.save();sec.capacity=2;sec.save()
    offer=get_doc('Admission Offer',offer.name);offer.submit()
    rows=get_list('Student',filters={'source_applicant':applicant.name},fields=['name']);assert len(rows)==1
    pupil=get_doc('Student',rows[0]['name']);assert pupil.current_class==cl.name and pupil.guardians[0].authorized_pickup==0
    assert len(get_list('Student Enrollment',filters={'student':pupil.name}))==1
    assert get_doc('Admission Application',app.name).status=='Enrolled'
    with pytest.raises(ValidationError):offer.cancel(reason='QA')

def test_one_off_charge_native_invoice_and_duplicate_across_terms(integrated_school):
    from decimal import Decimal
    from velora_erp.finance.engine import get_account_balance
    academic_data,ar,revenue,customer=integrated_school
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic_data
    next_term=new_doc('Academic Term',academic_session=s.name,term_name='Second',term_number=2,start_date='2027-01-05',end_date='2027-04-01').insert()
    cat=new_doc('Fee Category',school=a.name,category_name='Registration',is_recurring=0,erp_revenue_account=revenue.name).insert()
    fee=new_doc('Fee Structure',school=a.name,academic_session=s.name,school_grade=g.name,campus=c.name,items=[dict(fee_category=cat.name,term=t.name,amount=10000,is_mandatory=1)]).insert()
    sf=new_doc('Student Fee Structure',enrollment=e.name,fee_structure=fee.name,erp_customer_reference=customer.name).insert()
    b=new_doc('School Fee Bill',student_fee_structure=sf.name,academic_term=t.name,invoice_date='2026-09-01',due_date='2026-10-01',tax_review_reason='Synthetic no-tax review').insert()
    cat.is_recurring=1
    with pytest.raises(ValidationError,match='recurrence'):cat.save()
    fee.items[0].term=next_term.name;fee.save()
    with pytest.raises(ValidationError,match='One-off charge already'):new_doc('School Fee Bill',student_fee_structure=sf.name,academic_term=next_term.name).insert()
    b=get_doc('School Fee Bill',b.name);b.submit()
    inv=get_doc('Sales Invoice',get_list('Sales Invoice',filters={'source_doctype':'School Fee Bill','source_document':b.name},fields=['name'])[0]['name']);inv.submit()
    assert get_account_balance(ar.name)==Decimal('10000')
    inv.cancel(reason='QA');b=get_doc('School Fee Bill',b.name);b.cancel(reason='QA')
    assert get_account_balance(ar.name)==0
    new_doc('School Fee Bill',student_fee_structure=sf.name,academic_term=next_term.name).insert()

def test_parent_fee_portal_and_native_outstanding_report(integrated_school):
    from decimal import Decimal
    from velora.portal import create_portal_user
    from velora_schoolone.self_service import overview
    from velora.reporting.runner import run_report
    from velora.reporting.excel import report_to_xlsx
    from openpyxl import load_workbook
    from io import BytesIO
    academic_data,ar,revenue,customer=integrated_school
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic_data
    guardian=new_doc('Guardian',school=a.name,first_name='QA',last_name='Parent',phone='000').insert()
    st.append('guardians',dict(guardian=guardian.name,relationship='Mother',is_primary_contact=1));st.save()
    account=create_portal_user('fees@example.test','Parent','sample-password-123',roles=['SchoolOne Parent'])
    grant=new_doc('School Portal Access',school=a.name,portal_user_id=account['id'],portal_role='Parent',student=st.name,guardian=guardian.name,enabled=1).insert()
    cat=new_doc('Fee Category',school=a.name,category_name='Tuition',erp_revenue_account=revenue.name).insert()
    fee=new_doc('Fee Structure',school=a.name,academic_session=s.name,school_grade=g.name,campus=c.name,items=[dict(fee_category=cat.name,term=t.name,amount=10000,is_mandatory=1)]).insert()
    sf=new_doc('Student Fee Structure',enrollment=e.name,fee_structure=fee.name,erp_customer_reference=customer.name).insert()
    b=new_doc('School Fee Bill',student_fee_structure=sf.name,academic_term=t.name,invoice_date='2026-09-01',due_date='2026-10-01',tax_review_reason='Synthetic no-tax review').insert()
    assert 'fee_invoices' not in overview(account,{})['profiles'][0]
    grant.allow_fees=1;grant.save();assert overview(account,{})['profiles'][0]['fee_invoices']==[]
    b.submit();assert overview(account,{})['profiles'][0]['fee_invoices']==[]
    inv=get_doc('Sales Invoice',get_list('Sales Invoice',filters={'source_doctype':'School Fee Bill','source_document':b.name},fields=['name'])[0]['name']);inv.submit()
    assert Decimal(overview(account,{})['profiles'][0]['fee_invoices'][0]['outstanding'])==10000
    cash=new_doc('Account',account_code='1000',account_name='School Bank',account_group='SCHASSET',account_type='BANK',is_control_account=1,control_account_type='Bank').insert()
    receipt=new_doc('Receipt',receipt_date='2026-09-02',posting_date='2026-09-02',purpose='Customer Receipt',currency='NGN',exchange_rate=1,payment_method='Cash',cash_account=cash.name,narration='QA receipt',lines=[dict(account=ar.name,entry_side='Credit',amount=4000,party_type='Customer',party=customer.name,invoice_reference=inv.name,allocation_amount=4000)]).insert().submit()
    r=overview(account,{})['profiles'][0]['fee_invoices'][0];assert Decimal(r['outstanding'])==6000 and Decimal(r['settled'])==4000
    assert 'party' not in r
    result=run_report('School Outstanding Fees',{'school':a.name});assert len(result.rows)==1 and Decimal(str(result.rows[0].values['outstanding']))==6000
    assert load_workbook(BytesIO(report_to_xlsx(result))).active.max_row>1
    with session_as(Session('school-only',frozenset({'SchoolOne Administrator'}))):
        with pytest.raises(PermissionDenied):run_report('School Outstanding Fees',{'school':a.name})
    other=create_portal_user('otherfees@example.test','Other','sample-password-123',roles=['SchoolOne Parent']);assert overview(other,{})=={'profiles':[]}
    receipt.cancel(reason='QA');assert Decimal(overview(account,{})['profiles'][0]['fee_invoices'][0]['outstanding'])==10000
    inv=get_doc('Sales Invoice',inv.name);inv.cancel(reason='QA');assert overview(account,{})['profiles'][0]['fee_invoices']==[]
    assert run_report('School Outstanding Fees',{'school':a.name}).rows==[]
    grant.enabled=0;grant.save();assert overview(account,{})=={'profiles':[]}

def test_enrollment_latest_session_synchronization(academic):
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic
    student=get_doc('Student',st.name)
    assert student.current_class==cl.name and student.current_section==sec.name
    assert student.current_academic_session==s.name
    nxt=new_doc('Academic Session',school=a.name,session_name='2027/28',start_date='2027-09-01',end_date='2028-07-31').insert()
    grade=new_doc('School Grade',school=a.name,school_level=l.name,grade_name='Primary 2',sequence=2).insert()
    cls=new_doc('Class',school_grade=grade.name,academic_session=nxt.name,campus=c.name,capacity=1).insert()
    section=new_doc('Class Section',school_class=cls.name,section_name='A',capacity=1).insert()
    promoted=new_doc('Student Enrollment',student=st.name,school_class=cls.name,class_section=section.name,start_date='2027-09-01').insert()
    student=get_doc('Student',st.name)
    assert student.current_academic_session==nxt.name and student.current_class==cls.name and student.current_section==section.name
    assert get_doc('Student Enrollment',e.name).school_class==cl.name
    with pytest.raises(ValidationError):
        new_doc('Student Enrollment',student=st.name,school_class=cls.name,start_date='2027-09-01').insert()
    assert get_doc('Student',st.name).current_class==cls.name

def test_enrollment_integrity_report(academic):
    from velora.reporting.runner import run_report
    from velora.reporting.excel import report_to_xlsx
    from openpyxl import load_workbook
    from io import BytesIO
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic
    nxt=new_doc('Academic Session',school=a.name,session_name='2027/28',start_date='2027-09-01',end_date='2028-07-31').insert()
    grade=new_doc('School Grade',school=a.name,school_level=l.name,grade_name='Primary 2',sequence=2).insert()
    cls=new_doc('Class',school_grade=grade.name,academic_session=nxt.name,campus=c.name,capacity=1).insert()
    new_doc('Student Enrollment',student=st.name,school_class=cls.name,start_date='2027-09-01').insert()
    filters={'school':a.name,'as_of':'2026-12-05'}
    result=run_report('School Enrollment Integrity',filters)
    row=result.rows[0].values
    assert row['effective_class']==cl.name and row['latest_class']==cls.name and row['master_class']==cls.name
    assert row['finding']=='Matches latest registration'
    assert load_workbook(BytesIO(report_to_xlsx(result))).active.max_row>1
    result=run_report('School Enrollment Integrity',dict(filters,as_of='2027-08-01'))
    assert result.rows[0].values['effective_class'] is None
    pupil=get_doc('Student',st.name);pupil.current_class=cl.name;pupil.current_section=sec.name;pupil.current_academic_session=s.name;pupil.save()
    assert run_report('School Enrollment Integrity',filters).rows[0].values['finding']=='Master mismatch — review'
    b=school('OTHER'); other=new_doc('Campus',school=b.name,campus_code='B',campus_name='Other').insert()
    with pytest.raises(ValidationError):run_report('School Enrollment Integrity',dict(filters,campus=other.name))
    with session_as(Session('teacher',frozenset({'SchoolOne Teacher'}))):
        with pytest.raises(PermissionDenied):run_report('School Enrollment Integrity',filters)

def test_teacher_native_employee_mapping_and_live_portal_eligibility(integrated_school):
    from velora.portal import create_portal_user
    from velora_schoolone.self_service import overview
    academic_data,ar,revenue,customer=integrated_school
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic_data
    employee=new_doc('Employee',employee_code='SCH-T01',employee_name='Original Name',date_of_joining='2026-01-01').insert()
    teacher.employee=employee.name;teacher.save()
    assert teacher.employee_name=='Original Name' and str(teacher.joining_date)=='2026-01-01'
    account=create_portal_user('mappedteacher@example.test','Teacher','sample-password-123',roles=['SchoolOne Teacher'])
    new_doc('School Portal Access',school=a.name,portal_user_id=account['id'],portal_role='Teacher',teacher=teacher.name,enabled=1).insert()
    assert overview(account,{})['profiles'][0]['display_name']=='Original Name'
    employee.employee_name='Updated Name';employee.save()
    assert overview(account,{})['profiles'][0]['display_name']=='Updated Name'
    with session_as(Session('school-only',frozenset({'SchoolOne Administrator'}))):
        with pytest.raises(PermissionDenied):get_doc('Teacher',teacher.name).save()
    employee.employment_status='Suspended';employee.save()
    assert overview(account,{})=={'profiles':[]}
    with pytest.raises(ValidationError,match='eligible ERP employee'):get_doc('Teacher',teacher.name).save()

def test_fully_waived_bill_has_no_erp_invoice_or_ledger_effect(integrated_school):
    from velora_erp.finance.engine import get_account_balance
    data,ar,revenue,customer=integrated_school
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=data
    cat=new_doc('Fee Category',school=a.name,category_name='Tuition',is_recurring=1,erp_revenue_account=revenue.name).insert()
    fee=new_doc('Fee Structure',school=a.name,academic_session=s.name,school_grade=g.name,campus=c.name,items=[dict(fee_category=cat.name,term=t.name,amount=10000,is_mandatory=1)]).insert()
    sf=new_doc('Student Fee Structure',enrollment=e.name,fee_structure=fee.name,erp_customer_reference=customer.name).insert()
    b=new_doc('School Fee Bill',student_fee_structure=sf.name,academic_term=t.name,invoice_date='2026-09-01',due_date='2026-10-01',tax_review_reason='Reviewed synthetic waiver under net-fee policy').insert()
    sc=new_doc('Scholarship',school=a.name,academic_session=s.name,scholarship_name='Full scholarship',basis='Percentage',value=100).insert()
    fc=new_doc('Fee Concession',school_fee_bill=b.name,scholarship=sc.name,reason='Approved full tuition waiver').insert()
    with pytest.raises(ValidationError):b.submit()
    fc.submit();b=get_doc('School Fee Bill',b.name);b.save()
    assert b.net_amount==0 and b.concession_amount==10000
    with pytest.raises(ValidationError):new_doc('Payment Plan',school_fee_bill=b.name,installments=[dict(due_date='2026-10-01',amount=10000)]).insert()
    b.submit();assert b.docstatus==1
    assert not get_list('Sales Invoice',filters={'source_doctype':'School Fee Bill','source_document':b.name},fields=['name'])
    assert get_account_balance(ar.name)==0 and get_account_balance(revenue.name)==0
    from velora.reporting.runner import run_report
    report=run_report('School Fee Concession Register',{'school':a.name,'academic_term':t.name})
    assert len(report.rows)==1 and report.rows[0].values['finding']=='Fully waived'
    fc=get_doc('Fee Concession',fc.name);fc.cancel(reason='Reverse waiver')
    assert run_report('School Fee Concession Register',{'school':a.name}).rows[0].values['finding']=='Review concession cancellation or mismatch'
    b=get_doc('School Fee Bill',b.name);b.cancel(reason='Reverse waived bill')
    assert run_report('School Fee Concession Register',{'school':a.name}).rows==[]
    assert get_account_balance(ar.name)==0 and get_account_balance(revenue.name)==0


def test_applicant_and_teacher_own_planning_portal(academic):
    from velora.portal import create_portal_user
    from velora_schoolone.self_service import overview
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic
    applicant=new_doc('Applicant',school=a.name,first_name='Amy',last_name='Doe',gender='Female',date_of_birth='2020-01-01').insert()
    other=new_doc('Applicant',school=a.name,first_name='Other',last_name='Applicant',gender='Female',date_of_birth='2020-01-01').insert()
    for obj in (applicant,other):new_doc('Admission Application',applicant=obj.name,academic_session=s.name,applying_for_grade=g.name,application_date='2026-06-01').insert()
    user=create_portal_user('myapplication@example.test','Applicant','sample-password-123',roles=['SchoolOne Applicant'])
    grant=new_doc('School Portal Access',school=a.name,portal_user_id=user['id'],portal_role='Applicant',applicant=applicant.name,enabled=1).insert()
    assert 'applications' not in overview(user,{})['profiles'][0]
    grant.allow_application_status=1;grant.save()
    applications=overview(user,{})['profiles'][0]['applications']
    assert len(applications)==1 and applications[0]['status']=='Application recorded'
    grant.enabled=0;grant.save();assert overview(user,{})=={'profiles':[]}
    period=new_doc('Timetable Period',school=a.name,period_name='P1',sequence=1,start_time='08:00',end_time='09:00').insert()
    timetable=new_doc('Class Timetable',class_section=sec.name,academic_term=t.name).insert()
    other_teacher=new_doc('Teacher',school=a.name,employee_name='Other Teacher',subjects=[dict(subject=sub.name)]).insert()
    for day,obj in [('Monday',teacher),('Tuesday',other_teacher)]:new_doc('Class Timetable Entry',class_timetable=timetable.name,day_of_week=day,timetable_period=period.name,subject=sub.name,teacher=obj.name).insert()
    user=create_portal_user('myschedule@example.test','Teacher','sample-password-123',roles=['SchoolOne Teacher'])
    grant=new_doc('School Portal Access',school=a.name,portal_user_id=user['id'],portal_role='Teacher',teacher=teacher.name,enabled=1,allow_teacher_schedule=1).insert()
    rows=overview(user,{})['profiles'][0]['planned_schedule']
    assert len(rows)==1 and rows[0]['day']=='Monday' and rows[0]['status']=='Draft planning'
    grant.allow_teacher_schedule=0;grant.save();assert 'planned_schedule' not in overview(user,{})['profiles'][0]
    grant.allow_application_status=1
    with pytest.raises(ValidationError):grant.save()

def test_timetable_native_publication_and_cancellation(academic):
    from velora.portal import create_portal_user
    from velora_schoolone.self_service import overview
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic
    period=new_doc('Timetable Period',school=a.name,period_name='P1',sequence=1,start_time='08:00',end_time='09:00').insert()
    tt=new_doc('Class Timetable',class_section=sec.name,academic_term=t.name).insert()
    with pytest.raises(ValidationError):tt.submit()
    args=dict(class_timetable=tt.name,day_of_week='Monday',timetable_period=period.name,subject=sub.name,teacher=teacher.name,room='1')
    row=new_doc('Class Timetable Entry',**args).insert()
    tt.reload()
    with pytest.raises(ValidationError):tt.submit()
    tt.reload();tt.save();tt.submit();assert tt.status=='Published'
    user=create_portal_user('publish@example.test','Teacher','sample-password-123',roles=['SchoolOne Teacher'])
    new_doc('School Portal Access',school=a.name,portal_user_id=user['id'],portal_role='Teacher',teacher=teacher.name,enabled=1,allow_teacher_schedule=1).insert()
    assert overview(user,{})['profiles'][0]['planned_schedule'][0]['status']=='Published'
    row.room='2'
    with pytest.raises(ValidationError):row.save()
    with pytest.raises(ValidationError):row.reload().delete(ignore_permissions=True)
    period.end_time='09:30'
    with pytest.raises(ValidationError):period.save()
    with pytest.raises(ValidationError):new_doc('Class Timetable Entry',**{**args,'day_of_week':'Tuesday'}).insert()
    tt.reload();tt.cancel();assert tt.status=='Cancelled'
    assert overview(user,{})['profiles'][0]['planned_schedule']==[]
    replacement=new_doc('Class Timetable',class_section=sec.name,academic_term=t.name).insert()
    new_doc('Class Timetable Entry',**{**args,'class_timetable':replacement.name}).insert()
    replacement.reload();replacement.save();replacement.submit();assert replacement.status=='Published'

def test_timetable_native_workflow_and_review_snapshot(academic):
    from velora import workflows
    a,s,t,c,l,g,cl,sec,st,e,sub,teacher=academic
    workflows.save_definition(dict(name='QA Timetable Review',doctype='Class Timetable',initial_state='Review',state_field='workflow_state',states=[dict(name='Review'),dict(name='Cleared',allows_submit=True,locks_content=True)],transitions=[dict(action='Clear',from_state='Review',to_state='Cleared',roles=['SchoolOne Administrator'])]))
    period=new_doc('Timetable Period',school=a.name,period_name='P1',sequence=1,start_time='08:00',end_time='09:00').insert()
    tt=new_doc('Class Timetable',class_section=sec.name,academic_term=t.name).insert()
    row=new_doc('Class Timetable Entry',class_timetable=tt.name,day_of_week='Monday',timetable_period=period.name,subject=sub.name,teacher=teacher.name,room='1').insert()
    tt.reload();tt.save()
    with pytest.raises(ValidationError):tt.submit()
    instance=workflows.document_workflow('Class Timetable',tt.name)
    workflows.act(instance['instance_id'],'Clear')
    tt.reload();assert tt.workflow_state=='Cleared'
    row.room='2';row.save()
    with pytest.raises(ValidationError):tt.submit()
    row.reload();row.room='1';row.save()
    tt.reload();tt.submit();assert tt.status=='Published'
