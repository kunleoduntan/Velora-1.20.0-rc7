"""Real native ERP handoff tests; skip only when optional ERP source is absent."""
from datetime import date,timedelta
from decimal import Decimal
import pytest
import velora
from velora import new_doc,get_doc,get_list,db,Session,session_as
from velora.exceptions import ValidationError, PermissionDenied
from test_front_office import book,D,END
from test_hospitality import current,checkin,audit,charges,submit

@pytest.fixture
def integrated_hotel(tmp_path):
    pytest.importorskip('velora_erp');pytest.importorskip('velora_projectone')
    from velora_erp.setup import after_install
    velora.init(velora.configure(db_url=f'sqlite:///{tmp_path}/erp.db',apps=['velora_projectone','velora_erp','pmsone'],developer_mode=True));velora.migrate();after_install()
    from pmsone.setup import ensure_roles
    ensure_roles()
    yr=D.year
    new_doc('Financial Year',year_name=f'FY-{yr}',start_date=date(yr,1,1),end_date=date(yr,12,31),status='Open',is_current=1).insert()
    new_doc('Financial Period',period_name=f'FY-{yr}-P01',financial_year=f'FY-{yr}',period_number=1,start_date=date(yr,1,1),end_date=date(yr,12,31),status='Open').insert()
    for code,root in [('PMSASSET','Asset'),('PMSINCOME','Income')]:new_doc('Account Group',group_code=code,group_name=code,root_type=root,is_group=0).insert()
    ar=new_doc('Account',account_code='1100',account_name='Guest Receivables',account_group='PMSASSET',account_type='RECEIVABLE',is_control_account=1,control_account_type='Receivables',requires_party=1).insert()
    revenue=new_doc('Account',account_code='4000',account_name='Room Revenue',account_group='PMSINCOME',account_type='REVENUE').insert()
    new_doc('Customer Group',group_code='PMSCG',group_name='Guests',is_group=0).insert()
    customer=new_doc('Customer',customer_code='PMS-C001',customer_name='Guest Customer',customer_group='PMSCG',customer_type='Company',control_account=ar.name).insert()
    p=new_doc('Hospitality Property',property_code='H1',property_name='Hotel',currency='NGN').insert()
    rt=new_doc('Room Type',property=p.name,type_name='Deluxe',max_guests=2).insert()
    room=new_doc('Room',property=p.name,room_type=rt.name,room_number='101').insert()
    g=new_doc('Guest Profile',guest_name='Guest',erp_customer_reference=customer.name).insert()
    plan=new_doc('Rate Plan',property=p.name,room_type=rt.name,rate_plan_name='Standard',base_rate=150).insert()
    h=(p.name,[room.name],g.name,plan.name)
    try:yield h,ar,revenue,customer
    finally:velora.shutdown()


def test_native_billing_handoff_and_ledger(integrated_hotel):
    from velora_erp.finance.engine import get_account_balance
    from velora.reporting.runner import run_report
    h,ar,revenue,customer=integrated_hotel;current(h);b=book(h);checkin(h,b);audit(h)
    c=charges(b)[0]
    args=dict(property=h[0],reservation=b.name,charge_reference=c['name'],erp_revenue_account=revenue.name,invoice_date=D,due_date=D+timedelta(days=10),tax_treatment="Reviewed No Tax",tax_review_reason="Test fixture non-taxable supply")
    with session_as(Session('desk',frozenset({'PMSOne Front Desk'}))):
        with pytest.raises(PermissionDenied):new_doc('PMS Billing Request',**args).insert()
    with session_as(Session('pms-manager',frozenset({'PMSOne Manager'}))):
        with pytest.raises(PermissionDenied):submit('PMS Billing Request',**args)
    # A draft might have survived the failed submit, depending on whether creation was authorized.
    drafts=get_list('PMS Billing Request',filters={'charge_reference':c['name']},fields=['name']);
    for d in drafts:get_doc('PMS Billing Request',d['name']).delete()
    with session_as(Session('maker',frozenset({'PMSOne Manager','Accountant','Finance Manager'}))):
        request=submit('PMS Billing Request',**args)
    invs=get_list('Sales Invoice',filters={'source_doctype':request.doctype,'source_document':request.name},fields=['name','docstatus','net_amount']);assert len(invs)==1 and invs[0]['docstatus']==0 and invs[0]['net_amount']==150
    assert get_account_balance(ar.name)==0 and get_account_balance(revenue.name)==0
    inv=get_doc('Sales Invoice',invs[0]['name']);assert inv.party==customer.name
    with pytest.raises(ValidationError):new_doc('PMS Billing Request',**args).insert()
    duplicate=new_doc('Sales Invoice',party=customer.name,currency='NGN',exchange_rate=1,invoice_date=D,posting_date=D,due_date=request.due_date,source_doctype=request.doctype,source_document=request.name,party_reference=c['name'],narration=c['description'],lines=[dict(account=revenue.name,description=c['description'],amount=150,quantity=1,rate=150)])
    with pytest.raises(ValidationError,match='active invoice'):duplicate.insert()
    inv.lines[0].rate=200
    with pytest.raises(ValidationError,match='reconcile exactly'):inv.save()
    inv.reload();inv.source_doctype=None;inv.source_document=None
    with pytest.raises(ValidationError,match='detach'):inv.save()
    inv.reload();inv.lines[0].tax_rate=5
    with pytest.raises(ValidationError):inv.save()
    inv.reload();inv.submit();inv.reload()
    assert inv.docstatus==1 and inv.posting_batch
    assert get_account_balance(ar.name)==Decimal('150') and get_account_balance(revenue.name)==Decimal('-150')
    report=run_report('PMS Billing Reconciliation',{'property':h[0]});assert report.rows[0].values['state']=='Submitted'
    assert report.rows[0].values['outstanding']==150
    cash=new_doc('Account',account_code='1000',account_name='Hotel Cash',account_group='PMSASSET',account_type='BANK',is_control_account=1,control_account_type='Bank').insert()
    # Settle only through the standard ERP Receipt; no PMS settlement ledger.
    receipt=new_doc('Receipt',receipt_date=D,posting_date=D,purpose='Customer Receipt',currency='NGN',exchange_rate=1,payment_method='Cash',cash_account=cash.name,narration='Partial hotel settlement',lines=[dict(account=ar.name,entry_side='Credit',amount=60,party_type='Customer',party=customer.name,invoice_reference=inv.name,allocation_amount=60)]).insert().submit()
    report=run_report('PMS Billing Reconciliation',{'property':h[0]});assert report.rows[0].values['settled']==60 and report.rows[0].values['outstanding']==90
    assert get_account_balance(ar.name)==90 and get_account_balance(cash.name)==60
    # Another actual ERP receipt clears the remainder.
    new_doc('Receipt',receipt_date=D,posting_date=D,purpose='Customer Receipt',currency='NGN',exchange_rate=1,payment_method='Cash',cash_account=cash.name,narration='Balance hotel settlement',lines=[dict(account=ar.name,entry_side='Credit',amount=90,party_type='Customer',party=customer.name,invoice_reference=inv.name,allocation_amount=90)]).insert().submit()
    report=run_report('PMS Billing Reconciliation',{'property':h[0]});assert report.rows[0].values['settled']==150 and report.rows[0].values['outstanding']==0
    assert get_account_balance(ar.name)==0 and get_account_balance(cash.name)==150


def test_approved_tax_rule_and_balanced_posting(integrated_hotel):
    from velora_erp.finance.engine import get_account_balance
    h,ar,revenue,customer=integrated_hotel;current(h);b=book(h);checkin(h,b);audit(h)
    new_doc('Account Group',group_code='PMSTAX',group_name='Tax liabilities',root_type='Liability',is_group=0).insert()
    tax=new_doc('Account',account_code='2200',account_name='Output Tax',account_group='PMSTAX',account_type='TAX_PAYABLE').insert()
    jurisdiction=new_doc('Tax Jurisdiction',jurisdiction_code='PMSQA',jurisdiction_name='QA jurisdiction',enabled=1).insert()
    # Fictional QA jurisdiction/rate, not a Nigerian tax determination.
    rule=new_doc('Tax Rule',rule_code='PMSQA10',rule_name='QA Output tax',tax_type='VAT',jurisdiction=jurisdiction.name,method='Percentage',rate=10,rounding_precision=2,effective_from=D,tax_account=tax.name).insert().submit()
    assert rule.docstatus==1
    c=charges(b)[0];args=dict(property=h[0],reservation=b.name,charge_reference=c['name'],erp_revenue_account=revenue.name,invoice_date=D,due_date=D,tax_treatment='ERP Tax Rule',tax_review_reason='QA approved rule')
    with pytest.raises(ValidationError,match='approved ERP tax rule'):new_doc('PMS Billing Request',**args,tax_code='UNKNOWN').insert()
    request=submit('PMS Billing Request',**args,tax_code='PMSQA10');assert request.tax_amount==15
    inv=get_doc('Sales Invoice',get_list('Sales Invoice',filters={'source_doctype':request.doctype,'source_document':request.name},fields=['name'])[0]['name'])
    assert inv.net_amount==150 and inv.grand_total==165 and inv.tax_amount==15
    inv.submit();assert get_account_balance(ar.name)==165 and get_account_balance(revenue.name)==-150 and get_account_balance(tax.name)==-15
