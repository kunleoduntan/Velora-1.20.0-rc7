from datetime import date
from decimal import Decimal
import pytest
from pgsupport import db_url
import velora
from velora import new_doc,get_doc,get_list,Session,session_as
from velora.exceptions import ValidationError

START=date(2026,1,1);END=date(2026,12,31);AFTER=date(2027,1,15)
APPROVER=Session('approver@example.test',frozenset({'Finance Manager','System Manager'}))

@pytest.fixture(params=['standalone','erp'])
def world(tmp_path,request,monkeypatch):
    monkeypatch.setenv('VELORA_CHART','blank')
    apps=['velora_notify','velora_search']+(['velora_erp','velora_projectone','velora_governmentone','pmsone','carematrix','energyone','velora_admin','velora_governance'] if request.param=='erp' else [])+['nexestate']
    velora.configure(db_url=db_url(tmp_path),apps=apps,developer_mode=True);velora.init();velora.migrate()
    with session_as(Session('Administrator',frozenset({'System Manager'}))):
        w=dict(mode=request.param)
        e=new_doc('Estate',estate_name='E').insert();typ=new_doc('Property Type',property_type_name='Flat').insert()
        w['props']=[new_doc('Property',property_id=f'P-{i}',title=f'P{i}',estate=e.name,property_type=typ.name,building_size_sqm=a).insert() for i,a in ((1,100),(2,300))]
        w['estate']=e;w['tenant']=new_doc('Tenant',tenant_name='T').insert()
        w['landlord']=new_doc('Landlord',landlord_name='LL',management_fee_percent=10).insert()
        if request.param=='erp':
            from velora_erp.setup import after_install
            after_install()
            new_doc('Financial Year',year_name='FY-26',start_date=START,end_date=date(2027,12,31),status='Open',is_current=1).insert()
            for i in range(1,3):
                new_doc('Financial Period',period_name=f'FY-26-P{i:02d}',financial_year='FY-26',period_number=i,start_date=date(2026+i-1,1,1),end_date=date(2026+i-1,12,31),status='Open').insert()
            for c,r in [('A','Asset'),('L','Liability'),('I','Income')]:new_doc('Account Group',group_code=c,group_name=c,root_type=r,is_group=0).insert()
            ac=lambda code,name,g,k,**x:new_doc('Account',account_code=code,account_name=name,account_group=g,account_type=k,**x).insert()
            w['bank']=ac('1000','Bank','A','BANK',is_control_account=1,control_account_type='Bank')
            w['ar']=ac('1100','AR','A','RECEIVABLE',is_control_account=1,control_account_type='Receivables',requires_party=1)
            w['lf']=ac('2300','Landlord funds','L','ACCRUAL')
            w['adv']=ac('2200','Advances','L','CUSTOMER_ADVANCE')
            w['inc']=ac('4100','Commission','I','REVENUE');w['rev']=ac('4000','Rent','I','REVENUE')
            new_doc('Customer Group',group_code='CG',group_name='C',is_group=0).insert()
            w['cust']=new_doc('Customer',customer_code='C1',customer_name='Tenant',customer_group='CG',customer_type='Individual',control_account=w['ar'].name,advance_account=w['adv'].name).insert()
            w['ba']=new_doc('Bank Account',account_code='BA1',account_name='Main',gl_account=w['bank'].name,currency='NGN').insert()
        yield w
    velora.shutdown()

def approve(doc):
    with session_as(APPROVER):
        d=get_doc(doc.doctype,doc.name);d.approval_status='Approved';d.save();d.submit();d.reload()
    return d

def bal(a):
    from velora_erp.finance.engine import get_account_balance
    return get_account_balance(a.name)

def lease(w,landlord=True,deposit=0,prop=0):
    a=dict(property=w['props'][prop].name,tenant=w['tenant'].name,lease_start_date=START,lease_end_date=END,rent_amount=1000,billing_cycle='Monthly',security_deposit_amount=deposit)
    if landlord:a['landlord']=w['landlord'].name
    return new_doc('Lease Agreement',**a).insert().submit()

def collection(w,l,ref,amt=1000):
    return new_doc('Landlord Collection',lease=l.name,landlord=w['landlord'].name,collection_date=START,amount=amt,payment_method='Bank Transfer',payment_reference=ref,bank_account=w['ba'].name,landlord_liability_account=w['lf'].name,commission_income_account=w['inc'].name).insert()

def test_standalone_refuses_cleanly(world):
    w=world
    if w['mode']!='standalone':pytest.skip()
    l=lease(w,deposit=100)
    for dt,kw in [('Landlord Collection',dict(lease=l.name,landlord=w['landlord'].name,amount=10,collection_date=START)),('Security Deposit',dict(lease=l.name,deposit_amount=10,date_received=START))]:
        with pytest.raises(ValidationError,match='requires VeloraERP'):new_doc(dt,**kw).insert()

def test_landlord_agency_cycle(world):
    w=world
    if w['mode']!='erp':pytest.skip()
    l=lease(w)
    c=collection(w,l,'R-1').submit()
    assert (c.commission_amount,c.landlord_amount)==(100,900)
    rid=get_list('Receipt',filters={'source_doctype':'Landlord Collection','source_document':c.name},fields=['name'])[0]['name']
    assert bal(w['lf'])==0
    r=approve(get_doc('Receipt',rid))
    assert bal(w['bank'])==1000 and bal(w['lf'])==-900 and bal(w['inc'])==-100
    with pytest.raises(ValidationError,match='already been recorded'):collection(w,l,'R-1').submit()
    s_args=dict(landlord=w['landlord'].name,period_from=START,period_to=END,payment_date=START,payment_method='Bank Transfer',payment_reference='S-1',bank_account=w['ba'].name,landlord_liability_account=w['lf'].name)
    with pytest.raises(ValidationError,match='exceeds the funds'):new_doc('Landlord Settlement',net_payable=901,**s_args).insert().submit()
    with pytest.raises(ValidationError,match='Deductions'):new_doc('Landlord Settlement',net_payable=500,management_fee=5,**s_args).insert().submit()
    s=new_doc('Landlord Settlement',net_payable=900,**s_args).insert().submit()
    pid=get_list('Payment',filters={'source_doctype':'Landlord Settlement','source_document':s.name},fields=['name'])[0]['name']
    approve(get_doc('Payment',pid))
    assert bal(w['lf'])==0 and bal(w['bank'])==100
    with pytest.raises(ValidationError):c.cancel()
    with pytest.raises(ValidationError):get_doc('Receipt',rid).cancel()
    # a doc built outside the source cannot be forged
    with pytest.raises(ValidationError):
        new_doc('Receipt',receipt_date=START,posting_date=START,purpose='Other Receipt',currency='NGN',exchange_rate=1,payment_method='Bank Transfer',bank_account=w['ba'].name,source_doctype='Landlord Collection',source_document='nope',lines=[dict(account=w['lf'].name,entry_side='Credit',amount=5)]).insert()

def test_security_deposit_cycle(world):
    w=world
    if w['mode']!='erp':pytest.skip()
    l=lease(w,landlord=False,deposit=100)
    l.cancel();l=new_doc('Lease Agreement',property=w['props'][0].name,tenant=w['tenant'].name,lease_start_date=START,lease_end_date=END,rent_amount=1000,billing_cycle='Monthly',security_deposit_amount=100,erp_customer=w['cust'].name,erp_revenue_account=w['rev'].name,ownership_evidence='ev',tax_review_reason='qa').insert().submit()
    args=dict(lease=l.name,erp_customer=w['cust'].name,date_received=START,payment_method='Bank Transfer',payment_reference='D-1',bank_account=w['ba'].name)
    with pytest.raises(ValidationError,match='exceed'):new_doc('Security Deposit',deposit_amount=101,**args).insert().submit()
    d=new_doc('Security Deposit',deposit_amount=100,**args).insert().submit()
    rid=get_list('Receipt',filters={'source_doctype':'Security Deposit','source_document':d.name},fields=['name'])[0]['name']
    approve(get_doc('Receipt',rid))
    assert bal(w['adv'])==-100 and bal(w['bank'])==100
    def refund(day,amount):
        return new_doc('Payment',payment_date=day,posting_date=day,purpose='Customer Refund',refund_receipt=rid,currency='NGN',exchange_rate=1,payment_method='Bank Transfer',bank_account=w['ba'].name,party_type='Customer',customer=w['cust'].name,account=w['adv'].name,amount=amount,narration='Deposit refund')
    with pytest.raises(ValidationError,match='after the lease has ended'):refund(START,60).insert().submit()
    # apply 40 to the tenant's own rent invoice
    bill=new_doc('Rent Invoice',lease=l.name,tenant=w['tenant'].name,property=w['props'][0].name,invoice_date=START,due_date=START,rent_amount=1000,erp_customer=w['cust'].name,erp_revenue_account=w['rev'].name,ownership_evidence='ev',tax_review_reason='qa').insert().submit()
    inv=get_doc('Sales Invoice',get_list('Sales Invoice',filters={'source_doctype':'Rent Invoice','source_document':bill.name},fields=['name'])[0]['name']);inv=approve(inv) if inv.docstatus==0 and False else inv
    with session_as(APPROVER):
        inv.submit()
        a=new_doc('Unapplied Settlement',receipt=rid,sales_invoice=inv.name,settlement_date=START,amount=40,narration='Apply deposit to rent').insert()
        a=get_doc('Unapplied Settlement',a.name);a.approval_status='Approved';a.save();a.submit()
    dep=get_doc('Security Deposit',d.name)
    assert dep.applied_amount==40 and dep.status=='Held'
    with pytest.raises(ValidationError):refund(AFTER,61).insert().submit()
    with session_as(APPROVER):
        r=refund(AFTER,60).insert();r=get_doc('Payment',r.name);r.approval_status='Approved';r.save();r.submit()
    dep=get_doc('Security Deposit',d.name)
    assert dep.refunded_amount==60 and dep.status=='Fully Refunded'
    assert bal(w['adv'])==0

def test_service_charge(world):
    w=world
    if w['mode']!='erp':pytest.skip()
    b=new_doc('Service Charge Budget',estate=w['estate'].name,budget_year='2026',allocation_method='Area-based',items=[dict(category=cat,budgeted_amount=400) for cat in ()]) if False else None
    cat=new_doc('Service Charge Category',category_name='Security').insert()
    b=new_doc('Service Charge Budget',estate=w['estate'].name,budget_year='2026',allocation_method='Area-based',items=[dict(category=cat.name,budgeted_amount=4000)]).insert().submit()
    args=dict(service_charge_budget=b.name,billing_period_from=START,billing_period_to=date(2026,6,30),invoice_date=START,due_date=date(2026,1,31),erp_customer=w['cust'].name,erp_revenue_account=w['rev'].name)
    p1=w['props'][0].name
    with pytest.raises(ValidationError,match='exceed the property allocation'):new_doc('Service Charge Invoice',property=p1,amount=1001,**args).insert().submit()
    sc=new_doc('Service Charge Invoice',property=p1,amount=500,**args).insert().submit()
    assert sc.allocated_share==1000
    assert get_list('Sales Invoice',filters={'source_doctype':'Service Charge Invoice','source_document':sc.name},fields=['name'])
    with pytest.raises(ValidationError,match='overlaps'):new_doc('Service Charge Invoice',property=p1,amount=100,**args).insert().submit()
    with pytest.raises(ValidationError):b.cancel()


def test_concurrent_settlements_cannot_overpay(world):
    """Two settlements for the same funds submitted at the same moment: exactly one may succeed (needs a real multi-writer database)."""
    import os, threading
    w = world
    if w['mode'] != 'erp' or not os.environ.get('VELORA_TEST_PG_URL'):
        pytest.skip('concurrency is qualified on PostgreSQL only')
    l = lease(w)
    c = collection(w, l, 'R-C').submit()
    rid = get_list('Receipt', filters={'source_doctype': 'Landlord Collection', 'source_document': c.name}, fields=['name'])[0]['name']
    approve(get_doc('Receipt', rid))
    base = dict(landlord=w['landlord'].name, period_from=START, period_to=END, payment_date=START, payment_method='Bank Transfer', bank_account=w['ba'].name,
                landlord_liability_account=w['lf'].name, net_payable=900)
    docs = [new_doc('Landlord Settlement', payment_reference=f'CS-{i}', **base).insert() for i in range(2)]
    results, barrier = [], threading.Barrier(2)
    def go(name):
        try:
            with session_as(Session('Administrator', frozenset({'System Manager'}))):
                d = get_doc('Landlord Settlement', name)
                barrier.wait(timeout=20)
                d.submit()
            results.append('ok')
        except Exception as e:  # noqa: BLE001
            results.append(type(e).__name__)
    ts = [threading.Thread(target=go, args=(d.name,)) for d in docs]
    [t.start() for t in ts]; [t.join(60) for t in ts]
    assert sorted(results) == ['ValidationError', 'ok'], results
