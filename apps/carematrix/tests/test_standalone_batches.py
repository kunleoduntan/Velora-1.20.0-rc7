from datetime import date, timedelta
from decimal import Decimal
import pytest
import velora
from velora import new_doc, get_doc
from carematrix import host,ledger,standalone_stock
from carematrix.utils import billing,stock,folio
from tests.conftest import as_user
T=date.today()
@pytest.fixture
def standalone_site(tmp_path):
    velora.configure(db_url=f'sqlite:///{tmp_path}/standalone.db',apps=['velora_notify','carematrix'],developer_mode=True)
    velora.init();velora.migrate()
    from carematrix.setup import after_install
    after_install()
    s=get_doc('CareMatrix Settings','CareMatrix Settings');s.default_currency='NGN';s.pharmacy_warehouse='Main Pharmacy';s.save(ignore_permissions=True)
    yield
    velora.shutdown()

def patient():
    return new_doc('Healthcare Patient',first_name='Ada',last_name='Test',gender='Female',date_of_birth=date(1990,1,1),registration_date=T,mobile='08030000000').insert(ignore_permissions=True)
def payment(p,amount,purpose='Advance Payment',invoice=None):
    d=new_doc('Patient Payment',patient=p.name,payment_date=T,payment_amount=amount,mode_of_payment='Cash',purpose=purpose,invoice=invoice,refund_reason='Unused advance returned' if purpose=='Deposit Refund' else None);d.insert(ignore_permissions=True);d.submit(ignore_permissions=True);return d

def invoice(p,amount):
    d=new_doc('Patient Invoice',patient=p.name,invoice_date=T,due_date=T+timedelta(days=7),invoice_items=[dict(item_code='CONS',service_date=T,item_name='Consultation',kind='Consultation',qty=1,rate=amount,is_billable=1)]);d.insert(ignore_permissions=True);d.submit(ignore_permissions=True);return get_doc('Patient Invoice',d.name)

def test_standalone_billing(standalone_site):
    assert not ledger.integrated()
    p=patient();dep=payment(p,500); assert billing.deposit_balance(p.name)==500
    inv=invoice(p,350);assert float(inv.advance_applied)==350 and float(inv.outstanding_amount)==0
    assert billing.deposit_balance(p.name)==150
    refund=payment(p,100,'Deposit Refund');assert billing.deposit_balance(p.name)==50
    assert sum(Decimal(str(r.cash_amount or 0)) for r in host.get_all('CareMatrix Financial Event',filters={'event_type':'Allocation'},fields=['cash_amount']))==0
    refund.reload();refund.cancel(ignore_permissions=True);assert billing.deposit_balance(p.name)==150
    inv.cancel_reason='Correction';host.db.set_value('Patient Invoice',inv.name,'cancel_reason','Correction');inv.reload();inv.cancel(ignore_permissions=True);assert billing.deposit_balance(p.name)==500
    dep.reload();dep.cancel(ignore_permissions=True);assert billing.deposit_balance(p.name)==0

def test_standalone_receipt_cancel(standalone_site):
    p=patient();inv=invoice(p,100);pay=payment(p,60,'Invoice Payment',inv.name)
    assert ledger.outstanding(inv.sales_invoice)==40
    pay.reload();pay.cancel(ignore_permissions=True);assert ledger.outstanding(inv.sales_invoice)==100

def test_standalone_sensitive_access(standalone_site):
    p=patient()
    with as_user('doc@example.test','Doctor'):
        with pytest.raises(Exception,match='not allowed'):folio.request_access(p.name,'Clinical reason to request access','Sensitive')

def test_standalone_stock(standalone_site):
    new_doc('Dosage Form',dosage_form_name='Tablet',form_type='Solid').insert(ignore_permissions=True)
    m=new_doc('Healthcare Medication',medication_code='CM-MED',medication_name='Test medication',generic_name='Test',strength='100 mg',dosage_form='Tablet',medication_category='Other',selling_price=10).insert(ignore_permissions=True)
    b=new_doc('CareMatrix Stock Batch',medication=m.name,warehouse='Main Pharmacy',batch_number='B-1',expiry_date=T+timedelta(days=30),receipt_date=T,received_quantity=10,unit_cost=4,supplier_reference='GRN-1').insert(ignore_permissions=True);b.submit(ignore_permissions=True)
    assert stock.total_available(m.name,'Main Pharmacy')==10
    group=standalone_stock.issue(None,'Main Pharmacy',[dict(item_code=m.name,batch=b.name,quantity=6)],'test issue','Test source')
    assert stock.total_available(m.name,'Main Pharmacy')==4
    with pytest.raises(Exception,match='insufficient'):standalone_stock.issue(None,'Main Pharmacy',[dict(item_code=m.name,batch=b.name,quantity=5)],'test issue 2','Test source')
    standalone_stock.reverse(group);assert stock.total_available(m.name,'Main Pharmacy')==10

def test_native_script_delivery(standalone_site):
    from fastapi.testclient import TestClient
    from velora.api import create_app
    from pathlib import Path
    c=TestClient(create_app(auto_init=False))
    admin={'X-Velora-User':'Administrator','X-Velora-Roles':'System Manager'}
    import json
    paths=list(Path('carematrix/carematrix/doctype').glob('*/*.js'))
    assert len(paths)==14
    for p in paths:
        name=json.loads(p.with_suffix('.json').read_text())['name']
        r=c.get('/api/client_script/'+name,headers=admin)
        assert r.status_code==200,r.text
        assert p.read_text().strip() in r.text

def test_workflow_gates_invoice(standalone_site):
    from velora import workflows
    # Use the actual framework definition schema (no CareMatrix-specific approval engine).
    workflows.save_definition({'name':'Hospital billing approval','doctype':'Patient Invoice','state_field':'approval_status','enabled':True,'initial_state':'Draft',
        'states':[{'name':'Draft','initial':True},{'name':'Approved','allows_submit':True}],
        'transitions':[{'from_state':'Draft','to_state':'Approved','action':'Approve','roles':['System Manager']}]},system=True)
    p=patient()
    d=new_doc('Patient Invoice',patient=p.name,invoice_date=T,due_date=T,invoice_items=[dict(item_code='CONS',service_date=T,item_name='Consultation',qty=1,rate=100,is_billable=1)]).insert(ignore_permissions=True)
    with pytest.raises(Exception,match='approval workflow'):d.submit(ignore_permissions=True)
    assert not host.get_all('CareMatrix Financial Event',filters={'source_document':d.name})
