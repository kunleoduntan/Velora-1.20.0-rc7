"""The billing flow posts to the VeloraERP books: patient, deposit, invoice, payment."""
from carematrix import catalogue
from datetime import date, timedelta
from decimal import Decimal
from carematrix import ledger, host
from velora import new_doc, get_doc

T = date.today()


def test_flow_posts_to_velora_erp(books):
    from velora_erp.finance.engine import get_account_balance
    p = new_doc("Healthcare Patient", first_name="Ada", last_name="Obi", gender="Female", date_of_birth=date(1990, 1, 1), registration_date=T, mobile="08030000000")
    p.insert(ignore_permissions=True)
    dep = new_doc("Patient Payment", patient=p.name, payment_date=T, payment_amount=300, mode_of_payment="Cash", purpose="Advance Payment")
    dep.insert(ignore_permissions=True); dep.submit(ignore_permissions=True)
    inv = new_doc("Patient Invoice", patient=p.name, invoice_date=T, due_date=T + timedelta(days=7),
                  invoice_items=[{"item_code": catalogue.service_item("Consultation", "CONS", "Consultation"), "uom": "Nos", "item_name": "Consultation", "kind": "Consultation", "service_date": T, "qty": 1, "rate": 1000}])
    inv.insert(ignore_permissions=True); inv.submit(ignore_permissions=True)
    inv = get_doc("Patient Invoice", inv.name)
    assert host.db.exists("Sales Invoice", inv.sales_invoice)
    assert float(inv.advance_applied) == 300.0 and float(inv.outstanding_amount) == 700.0
    pay = new_doc("Patient Payment", patient=p.name, payment_date=T, payment_amount=700, mode_of_payment="Cash", invoice=inv.name)
    pay.insert(ignore_permissions=True); pay.submit(ignore_permissions=True)
    inv = get_doc("Patient Invoice", inv.name)
    assert float(inv.outstanding_amount) == 0.0 and inv.payment_status == "Paid"
    assert get_account_balance(books["1100"].name) == Decimal("0")


def test_cancelling_a_payment_reopens_the_invoice(books):
    p = new_doc("Healthcare Patient", first_name="Bola", last_name="Eze", gender="Female", date_of_birth=date(1991, 1, 1), registration_date=T, mobile="08030000001")
    p.insert(ignore_permissions=True)
    inv = new_doc("Patient Invoice", patient=p.name, invoice_date=T, due_date=T + timedelta(days=7),
                  invoice_items=[{"item_code": catalogue.service_item("Consultation", "CONS", "Consultation"), "uom": "Nos", "item_name": "Consultation", "kind": "Consultation", "service_date": T, "qty": 1, "rate": 1000}])
    inv.insert(ignore_permissions=True); inv.submit(ignore_permissions=True)
    pay = new_doc("Patient Payment", patient=p.name, payment_date=T, payment_amount=1000, mode_of_payment="Cash", invoice=inv.name)
    pay.insert(ignore_permissions=True); pay.submit(ignore_permissions=True)
    assert float(get_doc("Patient Invoice", inv.name).outstanding_amount) == 0.0
    pay.reload(); pay.cancel(ignore_permissions=True)
    assert float(get_doc("Patient Invoice", inv.name).outstanding_amount) == 1000.0


def test_external_invoice_is_source_locked_and_noncash_allocation_reverses(books, monkeypatch):
    import pytest
    from velora import get_count, get_list
    from velora_erp.finance.engine import get_account_balance
    p = new_doc('Healthcare Patient',first_name='A',last_name='B',gender='Female',date_of_birth=date(1990,1,1),registration_date=T,mobile='08030000002').insert(ignore_permissions=True)
    dep = new_doc('Patient Payment',patient=p.name,payment_date=T,payment_amount=300,mode_of_payment='Cash',purpose='Advance Payment').insert(ignore_permissions=True)
    dep.submit(ignore_permissions=True)
    before = get_account_balance(books['1010'].name)
    inv = new_doc('Patient Invoice',patient=p.name,invoice_date=T,due_date=T,invoice_items=[dict(item_code=catalogue.service_item('Consultation','TEST','Consultation'),uom='Nos',item_name='Consultation',kind='Consultation',service_date=T,qty=1,rate=1000)]).insert(ignore_permissions=True)
    inv.submit(ignore_permissions=True); inv.reload()
    assert get_account_balance(books['1010'].name)==before
    assert get_count('Receipt')==1 and get_count('Payment')==0
    assert get_count('Unapplied Settlement')==1
    # Reject a historical mismatched Receipt source even when the Patient Payment link exists.
    from carematrix import erp_deposits
    from velora import db
    original=host.get_doc
    def wrong_receipt(doctype,*args,**kwargs):
        d=original(doctype,*args,**kwargs)
        if doctype=='Receipt': d.source_document='WRONG-SOURCE'
        return d
    with monkeypatch.context() as mp, db.transaction():
        mp.setattr(host,'get_doc',wrong_receipt)
        existing=get_doc('Unapplied Settlement',get_list('Unapplied Settlement',fields=['name'])[0]['name'])
        with pytest.raises(Exception,match='receipt source does not match'):
            erp_deposits.guard_settlement(existing)
    si=get_doc('Sales Invoice',inv.sales_invoice)
    def duplicate(source, rate):
        return ledger.raise_invoice(customer=si.party,invoice_date=T,due_date=T,currency='NGN',source=('Patient Invoice',source),reference=source,rows=[dict(qty=1,rate=rate,item_code=si.lines[0].item_code,uom='Nos',description='Consultation',kind='Consultation')],default_account=books['4000'].name)
    with pytest.raises(Exception): duplicate('NO-SUCH-INVOICE',1000)
    with pytest.raises(Exception): duplicate(inv.name,999)
    with pytest.raises(Exception): si.cancel(ignore_permissions=True)
    with pytest.raises(Exception): dep.reload();dep.cancel(ignore_permissions=True)
    allocation=get_doc('Unapplied Settlement',get_list('Unapplied Settlement',fields=['name'])[0]['name'])
    allocation.cancel(ignore_permissions=True);inv.reload()
    assert float(inv.advance_applied)==0 and float(inv.outstanding_amount)==1000
    assert get_account_balance(books['1010'].name)==before
    dep.reload();dep.cancel(ignore_permissions=True)
    assert get_account_balance(books['1010'].name)==0


def test_patient_refund_requires_its_healthcare_source_and_capitation_posts(books):
    import pytest
    from carematrix.utils.billing import deposit_balance
    from velora_erp.finance.engine import get_account_balance
    p=new_doc('Healthcare Patient',first_name='Refund',last_name='Test',gender='Female',date_of_birth=date(1990,1,1),registration_date=T,mobile='08030000003').insert(ignore_permissions=True)
    dep=new_doc('Patient Payment',patient=p.name,payment_date=T,payment_amount=500,mode_of_payment='Cash',purpose='Advance Payment').insert(ignore_permissions=True);dep.submit(ignore_permissions=True)
    p.reload()
    with pytest.raises(Exception,match='Refund healthcare deposits'):
        ledger.refund(customer=p.customer,amount=100,method='Cash',on=T)
    assert get_account_balance(books['1010'].name)==500
    refund=new_doc('Patient Payment',patient=p.name,payment_date=T,payment_amount=100,mode_of_payment='Cash',purpose='Deposit Refund',refund_reason='Patient request').insert(ignore_permissions=True);refund.submit(ignore_permissions=True)
    assert deposit_balance(p.name)==400 and get_account_balance(books['1010'].name)==400
    inv=new_doc('Patient Invoice',patient=p.name,invoice_date=T,due_date=T,invoice_items=[dict(item_code=catalogue.service_item('Consultation','REF','Consultation'),uom='Nos',item_name='Consultation',kind='Consultation',service_date=T,qty=1,rate=100)]).insert(ignore_permissions=True);inv.submit(ignore_permissions=True);inv.reload()
    assert float(inv.advance_applied or 0)==100 and float(inv.outstanding_amount)==0
    refund.reload(); dep.reload()
    assert refund.refund_deposit==dep.name
    assert get_doc("Payment",refund.refund_reference).refund_receipt==dep.payment_entry
    assert deposit_balance(p.name)==300
    assert get_account_balance(books["1010"].name)==400
    h=new_doc('Healthcare Insurance Company',insurance_company_name='ERP Capitation',pays_capitation=1,capitation_rate=100,capitated_categories=[{'kind':'Consultation'}]).insert(ignore_permissions=True)
    policy=new_doc('Health Insurance Policy',policy_number='ERP-P1',patient=p.name,insurance_company=h.name,policy_type='HMO',start_date=T-timedelta(days=30),expiry_date=T+timedelta(days=60),coverage_percentage=100,is_our_facility_pcp=1).insert(ignore_permissions=True);policy.submit(ignore_permissions=True)
    run=new_doc('HMO Capitation Run',hmo=h.name,month=T,rate_per_life=100,lives=[{'health_insurance_policy':policy.name,'included':1}]).insert(ignore_permissions=True);run.submit(ignore_permissions=True);run.reload()
    si=get_doc('Sales Invoice',run.sales_invoice)
    assert si.docstatus==1 and si.source_doctype=='HMO Capitation Run' and si.source_document==run.name and ledger.outstanding(si.name)==100


def test_refund_requires_explicit_deposit_and_reverses(books):
    import pytest
    from carematrix.utils.billing import deposit_balance
    from velora_erp.finance.engine import get_account_balance
    p=new_doc('Healthcare Patient',first_name='Multiple',last_name='Deposits',gender='Female',date_of_birth=date(1990,1,1),registration_date=T,mobile='08030000004').insert(ignore_permissions=True)
    def deposit(amount):
        d=new_doc('Patient Payment',patient=p.name,payment_date=T,payment_amount=amount,mode_of_payment='Cash',purpose='Advance Payment').insert(ignore_permissions=True);d.submit(ignore_permissions=True);return d
    a,b=deposit(200),deposit(300)
    def refund(amount, original=None):
        d=new_doc('Patient Payment',patient=p.name,payment_date=T,payment_amount=amount,mode_of_payment='Cash',purpose='Deposit Refund',refund_reason='Patient request',refund_deposit=original).insert(ignore_permissions=True);d.submit(ignore_permissions=True);return d
    with pytest.raises(Exception,match='Select one original patient deposit'):
        refund(100)
    with pytest.raises(Exception,match='Select one original patient deposit'):
        refund(201,a.name)
    r=refund(100,a.name)
    assert deposit_balance(p.name)==400
    assert get_account_balance(books['1010'].name)==400
    with pytest.raises(Exception):
        a.reload(); a.cancel(ignore_permissions=True)
    r.reload();r.cancel(ignore_permissions=True)
    assert deposit_balance(p.name)==500
    assert get_account_balance(books['1010'].name)==500
    a.reload();a.cancel(ignore_permissions=True)
    assert deposit_balance(p.name)==300


def test_erp_capitation_remittance_reversal(books):
    import pytest
    from velora_erp.finance.engine import get_account_balance
    p=new_doc('Healthcare Patient',first_name='Capitation',last_name='Reversal',gender='Female',date_of_birth=date(1990,1,1),registration_date=T,mobile='08030000999').insert(ignore_permissions=True)
    h=new_doc('Healthcare Insurance Company',insurance_company_name='Capitation Reversal HMO',pays_capitation=1,capitation_rate=100,capitated_categories=[{'kind':'Consultation'}]).insert(ignore_permissions=True)
    policy=new_doc('Health Insurance Policy',policy_number='REV-P1',patient=p.name,insurance_company=h.name,policy_type='HMO',start_date=T-timedelta(days=30),expiry_date=T+timedelta(days=60),coverage_percentage=100,is_our_facility_pcp=1).insert(ignore_permissions=True);policy.submit(ignore_permissions=True)
    run=new_doc('HMO Capitation Run',hmo=h.name,month=T,rate_per_life=100,lives=[{'health_insurance_policy':policy.name,'included':1}]).insert(ignore_permissions=True);run.submit(ignore_permissions=True);run.reload()
    cash=get_account_balance(books['1010'].name);wht=get_account_balance(books['1300'].name)
    rem=new_doc('HMO Remittance',hmo=h.name,remittance_date=T,payment_reference='REV-001',mode_of_payment='Cash',amount_received=70,withholding_tax=10,items=[{'item_type':'Capitation','capitation_run':run.name,'amount_paid':70,'wht_amount':10}]).insert(ignore_permissions=True);rem.submit(ignore_permissions=True);rem.reload()
    receipt=get_doc('Receipt',rem.items[0].payment_entry)
    assert ledger.outstanding(run.sales_invoice)==20
    assert get_account_balance(books['1010'].name)==cash+70
    assert get_account_balance(books['1300'].name)==wht+10
    with pytest.raises(Exception,match='original HMO Remittance'):receipt.cancel(ignore_permissions=True)
    rem.reload();rem.cancel(ignore_permissions=True);run.reload()
    assert get_doc('Receipt',receipt.name).docstatus==2
    assert ledger.outstanding(run.sales_invoice)==100 and float(run.amount_outstanding)==100
    assert get_account_balance(books['1010'].name)==cash
    assert get_account_balance(books['1300'].name)==wht


def test_refund_source_guard_and_read_only_linkage_report(books):
    import pytest
    from io import BytesIO
    from openpyxl import load_workbook
    from velora import db
    from velora.db.tables import get_table
    from velora.reporting.runner import run_report
    from velora.reporting.service import export_report
    from tests.conftest import as_user
    from carematrix import erp_deposits
    p=new_doc('Healthcare Patient',first_name='Linkage',last_name='Test',gender='Female',date_of_birth=date(1990,1,1),registration_date=T,mobile='08030000991').insert(ignore_permissions=True)
    dep=new_doc('Patient Payment',patient=p.name,payment_date=T,payment_amount=500,mode_of_payment='Cash',purpose='Advance Payment').insert(ignore_permissions=True);dep.submit(ignore_permissions=True);dep.reload();p.reload()
    receipt=get_doc('Receipt',dep.payment_entry)
    with db.transaction():
        erp_deposits.verify_deposit_receipt(receipt,dep.name,p.customer)
        receipt.lines[0].amount=499
        with pytest.raises(Exception,match='amount or customer differs'):
            erp_deposits.verify_deposit_receipt(receipt,dep.name,p.customer)
    refund=new_doc('Patient Payment',patient=p.name,payment_date=T,payment_amount=100,mode_of_payment='Cash',purpose='Deposit Refund',refund_reason='Test',refund_deposit=dep.name).insert(ignore_permissions=True);refund.submit(ignore_permissions=True);refund.reload()
    name='Patient Refund Linkage Review'
    filters={'patient':p.name}
    report=run_report(name,filters).to_dict()['rows']
    assert report[0]['values']['state']=='References match — financial review still required'
    data,filename=export_report(name,filters)
    assert filename.endswith('.xlsx') and load_workbook(BytesIO(data)).sheetnames
    with as_user('nobody@example.test','Nobody'):
        with pytest.raises(Exception):run_report(name,filters)
    # Simulate a legacy missing reference; audit reads must not repair or repost it.
    with db.transaction() as c:
        t=get_table('Patient Payment');c.execute(t.update().where(t.c.name==refund.name).values(refund_deposit=None))
    assert run_report(name,filters).to_dict()['rows'][0]['values']['state']=='Missing original deposit or refund reference'
    assert not get_doc('Patient Payment',refund.name).refund_deposit
