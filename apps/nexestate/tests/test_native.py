from pgsupport import db_url
import pytest
import velora
from velora import new_doc,get_doc,Session,session_as
from velora.exceptions import ValidationError
from velora.meta.registry import registry
from velora.reporting.runner import run_report
from velora.reporting.excel import report_to_xlsx

@pytest.fixture(scope='module', params=['standalone','pms_only','erp_only','erp_pms','integrated'])
def site(tmp_path_factory,request):
    apps=['velora_notify','velora_search']
    if request.param in ('erp_only','erp_pms'): apps+=['velora_erp','velora_projectone']
    if request.param in ('pms_only','erp_pms'): apps+=['pmsone']
    if request.param=='integrated': apps+=['velora_erp','velora_projectone','velora_governmentone','pmsone','carematrix','energyone','velora_admin','velora_governance']
    velora.configure(db_url=db_url(tmp_path_factory.mktemp('nex')),apps=apps+['nexestate'],developer_mode=True)
    velora.init();velora.migrate()
    yield
    velora.shutdown()

@pytest.fixture(autouse=True)
def admin(site):
    with session_as(Session('Administrator',frozenset({'System Manager'}))):yield

def test_registry():
    docs=[d for d in registry.all() if d.app=='nexestate']
    assert len(docs)==112
    assert sum(d.istable for d in docs)==17
    for d in docs:
        if not d.istable: assert registry.controller_for(d.name)

def test_master_and_report():
    estate=new_doc('Estate',estate_name='Example Estate').insert()
    typ=new_doc('Property Type',property_type_name='Apartment').insert()
    phase=new_doc('Estate Phase',phase_name='Phase 1',estate=estate.name).insert()
    b=new_doc('Estate Building',building_name='Block A',estate=estate.name).insert()
    floor=new_doc('Estate Floor',floor_name='First',building=b.name).insert()
    prop=new_doc('Property',property_id='P-001',title='Example property',estate=estate.name,property_type=typ.name,phase=phase.name,building=b.name,floor=floor.name).insert()
    assert get_doc('Property',prop.name).status=='Available'
    result=run_report('NexEstate Property Status')
    assert result.rows
    assert report_to_xlsx(result)[:2]==b'PK'
    other=new_doc('Estate',estate_name='Other Estate').insert()
    with pytest.raises(ValidationError): new_doc('Property',property_id='P-002',title='Bad property',estate=other.name,property_type=typ.name,phase=phase.name).insert()
    with pytest.raises(ValidationError): new_doc('Property',property_id='P-003',title='Bad status',estate=estate.name,property_type=typ.name,status='Sold').insert()
    with pytest.raises(ValidationError): new_doc('Estate',estate_name='Bad latitude',latitude=100).insert()

def test_staged():
    with pytest.raises(ValidationError): new_doc('Rent Invoice').insert()

def test_guest():
    from velora.permissions import has_permission
    with session_as(Session('guest',frozenset({'Guest'}))):
        assert not has_permission(registry.get('Property'),'read')

def test_people_and_leads():
    owner=new_doc('Landlord',landlord_name='Example owner',management_fee_percent=12).insert()
    assert get_doc('Landlord',owner.name).management_fee_percent==12
    with pytest.raises(ValidationError): new_doc('Landlord',landlord_name='Bad fee',management_fee_percent=101).insert()
    tenant=new_doc('Tenant',tenant_name='Prospective tenant').insert()
    assert tenant.status=='Prospect'
    with pytest.raises(ValidationError): new_doc('Tenant',tenant_name='Bad status',status='Active').insert()
    new_doc('Property Lead',lead_name='Example lead',email='example@example.invalid').insert()
    with pytest.raises(ValidationError): new_doc('Property Lead',lead_name='Missing contact').insert()
    with pytest.raises(ValidationError): new_doc('Property Lead',lead_name='Bad conversion',email='example@example.invalid',status='Converted').insert()

def test_staged_controllers_and_reports():
    from nexestate.controls import StagedDocument
    from velora.app_hubs import visible_app_hubs
    from velora.permissions import has_permission
    for d in registry.all():
        if d.app=='nexestate' and not d.istable and d.hide_from_menu:
            assert issubclass(registry.controller_for(d.name),StagedDocument)
            with pytest.raises(ValidationError): new_doc(d.name).insert()
    hubs=visible_app_hubs(registry,lambda d:has_permission(d,'read'),lambda r:True)
    hub=next(h for h in hubs if h['app']=='nexestate')
    assert sum(len(g.get('doctypes',[])) for g in hub["groups"])==40
    for name in ('NexEstate Property by Estate','NexEstate Lead Pipeline','NexEstate Landlord Status','NexEstate Tenant Prospects'):
        result=run_report(name)
        assert result.rows
        assert report_to_xlsx(result)[:2]==b'PK'
    with session_as(Session('guest',frozenset({'Guest'}))):
        assert not any(h['app']=='nexestate' for h in visible_app_hubs(registry,lambda d:has_permission(d,'read'),lambda r:False))

def test_operational_registers():
    from datetime import date
    e=new_doc('Estate',estate_name='Operations Estate').insert()
    typ=new_doc('Property Type',property_type_name='Office').insert()
    p=new_doc('Property',property_id='OPS-001',title='Office',estate=e.name,property_type=typ.name).insert()
    f=new_doc('NexEstate Facility',facility_name='Generator',estate=e.name,facility_type='Generator',status='Operational').insert()
    assert get_doc(f.doctype,f.name).status=='Operational'
    cat=new_doc('Complaint Category',category_name='Noise').insert()
    args=dict(property=p.name,category=cat.name,priority='High',status='Open',description='Noise',is_anonymous=1)
    c=new_doc('Complaint',**args).insert()
    with pytest.raises(ValidationError):new_doc('Complaint',**args,complainant_name='Identity').insert()
    c.status='Resolved'
    with pytest.raises(ValidationError):c.save()
    c.reload();c.status='Resolved';c.resolution_notes='Inspection completed';c.save()
    m=new_doc('NexEstate Maintenance Request',property=p.name,issue_type='Electrical',priority='High',status='Open',reported_date=date(2026,1,1),description='Fault').insert()
    assert get_doc(m.doctype,m.name).status=='Open'
    l=new_doc('Legal Case',case_title='Boundary',case_type='Property Dispute',estate=e.name,property=p.name,status='Open',filed_date=date(2026,1,1),description='Dispute').insert()
    l.status='Resolved'
    with pytest.raises(ValidationError):l.save()
    i=dict(policy_number='OPS-INS',policy_type='Property',insurer='QA insurer',estate=e.name,property=p.name,status='Active',coverage_amount=1000,premium_amount=10,start_date=date(2026,1,1),expiry_date=date(2026,12,31))
    new_doc('Insurance Policy',**i).insert()
    with pytest.raises(ValidationError):new_doc('Insurance Policy',**dict(i,policy_number='BAD',coverage_amount=0)).insert()

def test_manual_meter_chain():
    from datetime import date
    e=new_doc('Estate',estate_name='Meter Estate').insert()
    typ=new_doc('Property Type',property_type_name='Meter Unit').insert()
    p=new_doc('Property',property_id='M-001',title='Meter Unit',estate=e.name,property_type=typ.name).insert()
    u=new_doc('Utility Type',utility_type_name='Electricity').insert()
    t=new_doc('Utility Tariff',tariff_name='Meter Tariff',utility_type=u.name,billing_model='Flat Rate',flat_rate_per_unit=100).insert()
    m=new_doc('Utility Meter',meter_number='M-001',property=p.name,utility_type=u.name,tariff=t.name,opening_date=date(2026,1,1),opening_reading=100,opening_evidence='Opening inspection').insert()
    def read(day,val): return new_doc('NexEstate Meter Reading',meter=m.name,reading_date=date(2026,1,day),current_reading=val,reading_evidence='Manual log').insert().submit()
    a=read(2,110);b=read(3,125)
    assert a.consumption==10 and b.consumption==15
    with pytest.raises(ValidationError):read(4,120)
    with pytest.raises(ValidationError):read(3,130)
    with pytest.raises(ValidationError):a.cancel()
    b.cancel();c=read(3,130);assert c.consumption==20
    c.cancel();a.reload().cancel()

    result=run_report('NexEstate Meter Status');assert result.rows and report_to_xlsx(result)[:2]==b'PK'
