from datetime import date
from decimal import Decimal
import pytest
from pgsupport import db_url
import velora
from velora import new_doc,get_doc,get_list,Session,session_as
from velora.exceptions import ValidationError

@pytest.fixture(params=['standalone','erp'])
def context(tmp_path,request,monkeypatch):
    monkeypatch.setenv('VELORA_CHART','blank')
    apps=['velora_notify','velora_search']+(['velora_erp','velora_projectone','velora_governmentone','pmsone','carematrix','energyone','velora_admin','velora_governance'] if request.param=='erp' else [])+['nexestate']
    velora.configure(db_url=db_url(tmp_path),apps=apps,developer_mode=True);velora.init();velora.migrate()
    with session_as(Session('Administrator',frozenset({'System Manager'}))):
        if request.param=='erp':
            from velora_erp.setup import after_install
            after_install()
        e=new_doc('Estate',estate_name='Test Estate').insert();typ=new_doc('Property Type',property_type_name='Apartment').insert()
        p=new_doc('Property',property_id='P-1',title='P1',estate=e.name,property_type=typ.name).insert()
        t=new_doc('Tenant',tenant_name='Tenant').insert();b=new_doc('Property Buyer',buyer_name='Buyer').insert()
        yield request.param,p,t,b
    velora.shutdown()

def test_contracts_and_billing(context):
    mode,p,t,b=context
    start=date(2026,1,1);end=date(2026,12,31)
    args=dict(property=p.name,buyer=b.name,reservation_date=start,expiry_date=end)
    r=new_doc('Property Reservation',**args).insert().submit()
    dup=new_doc('Property Reservation',**args).insert()
    with pytest.raises(ValidationError,match='Conflicting reservation'):dup.submit()
    lease_args=dict(property=p.name,tenant=t.name,lease_start_date=start,lease_end_date=end,rent_amount=150,billing_cycle='Monthly')
    if mode=='erp':
        new_doc('Financial Year',year_name='FY-2026',start_date=start,end_date=end,status='Open',is_current=1).insert()
        new_doc('Financial Period',period_name='FY-2026-P01',financial_year='FY-2026',period_number=1,start_date=start,end_date=end,status='Open').insert()
        for code,root in [('NEXASSET','Asset'),('NEXINCOME','Income')]:new_doc('Account Group',group_code=code,group_name=code,root_type=root,is_group=0).insert()
        ar=new_doc('Account',account_code='1100',account_name='Rent Receivables',account_group='NEXASSET',account_type='RECEIVABLE',is_control_account=1,control_account_type='Receivables',requires_party=1).insert()
        rev=new_doc('Account',account_code='4000',account_name='Rent Revenue',account_group='NEXINCOME',account_type='REVENUE').insert()
        new_doc('Customer Group',group_code='NEXCG',group_name='Tenants',is_group=0).insert()
        c=new_doc('Customer',customer_code='NEX-C001',customer_name='Tenant Customer',customer_group='NEXCG',customer_type='Individual',control_account=ar.name).insert()
        lease_args.update(erp_customer=c.name,erp_revenue_account=rev.name,ownership_evidence='QA ownership evidence',tax_review_reason='QA fixture only')
    l=new_doc('Lease Agreement',**lease_args).insert()
    with pytest.raises(ValidationError,match='Conflicting reservation'):l.submit()
    r.cancel(); l.reload();l.submit()
    duplicate=new_doc('Lease Agreement',**lease_args).insert()
    with pytest.raises(ValidationError,match='Conflicting lease'):duplicate.submit()
    rent_args=dict(lease=l.name,tenant=t.name,property=p.name,invoice_date=start,due_date=start,rent_amount=150,ownership_evidence='QA ownership evidence',tax_review_reason='QA fixture only')
    if mode=='standalone':
        with pytest.raises(ValidationError,match='requires VeloraERP'):new_doc('Rent Invoice',**rent_args).insert()
        exercise_utility(p,l,start); l.cancel(); exercise_sale(p,b,start);return
    rent_args.update(erp_customer=c.name,erp_revenue_account=rev.name)
    bill=new_doc('Rent Invoice',**rent_args).insert().submit()
    inv=get_doc('Sales Invoice',get_list('Sales Invoice',filters={'source_doctype':'Rent Invoice','source_document':bill.name},fields=['name'])[0]['name'])
    from velora_erp.finance.engine import get_account_balance
    assert inv.docstatus==0 and get_account_balance(ar.name)==0
    with pytest.raises(ValidationError,match='Duplicate rent cycle'):new_doc('Rent Invoice',**rent_args).insert().submit()
    inv.lines[0].rate=200
    with pytest.raises(ValidationError):inv.save()
    inv.reload();inv.submit();inv.reload()
    assert inv.posting_batch and get_account_balance(ar.name)==Decimal('150') and get_account_balance(rev.name)==Decimal('-150')
    cash=new_doc('Account',account_code='1000',account_name='Cash',account_group='NEXASSET',account_type='BANK',is_control_account=1,control_account_type='Bank').insert()
    receipt=new_doc('Receipt',receipt_date=start,posting_date=start,purpose='Customer Receipt',currency='NGN',exchange_rate=1,payment_method='Cash',cash_account=cash.name,lines=[dict(account=ar.name,entry_side='Credit',amount=60,party_type='Customer',party=c.name,invoice_reference=inv.name,allocation_amount=60)]).insert().submit()
    assert get_account_balance(ar.name)==90 and get_account_balance(cash.name)==60
    receipt.cancel();assert get_account_balance(ar.name)==150 and get_account_balance(cash.name)==0
    with pytest.raises(ValidationError):bill.cancel()
    bill.reload();inv.cancel();bill.cancel();exercise_utility(p,l,start,rev,ar);l.cancel()
    assert get_account_balance(ar.name)==0 and get_account_balance(rev.name)==0

    exercise_sale(p,b,start,c,rev,ar)

def exercise_sale(p,b,start,c=None,rev=None,ar=None):
    plan=new_doc('Estate Payment Plan',plan_name='Cash sale',plan_type='Outright',down_payment_percent=100,number_of_installments=0).insert()
    args=dict(buyer=b.name,property=p.name,agreement_date=start,sale_price=250,payment_plan=plan.name)
    if c:
        args.update(erp_customer=c.name,erp_revenue_account=rev.name,transfer_evidence='QA transfer',tax_review_reason='QA no tax',cost_accounting_evidence='QA cost treatment')
    sale=new_doc('Sales Agreement',**args).insert().submit()
    with pytest.raises(ValidationError,match='Property already committed'):new_doc('Sales Agreement',**args).insert().submit()
    if c:
        from velora_erp.finance.engine import get_account_balance
        inv=get_doc('Sales Invoice',get_list('Sales Invoice',filters={'source_doctype':'Sales Agreement','source_document':sale.name},fields=['name'])[0]['name'])
        assert inv.docstatus==0 and get_account_balance(ar.name)==0
        inv.lines[0].rate=300
        with pytest.raises(ValidationError):inv.save()
        inv.reload();inv.submit();assert get_account_balance(ar.name)==250
        with pytest.raises(ValidationError,match='Cancel'):sale.cancel()
        sale.reload();inv.cancel();assert get_account_balance(ar.name)==0
    sale.cancel()


def exercise_utility(p,lease,start,rev=None,ar=None):
    u=new_doc('Utility Type',utility_type_name='Electricity').insert()
    tariff=new_doc('Utility Tariff',tariff_name='QA flat',utility_type=u.name,billing_model='Flat Rate',flat_rate_per_unit=12,fixed_charge=5).insert()
    meter=new_doc('Utility Meter',meter_number='QA-M',property=p.name,utility_type=u.name,tariff=tariff.name,opening_date=start,opening_reading=100,opening_evidence='QA opening').insert()
    day=date(2026,1,2)
    reading=new_doc('NexEstate Meter Reading',meter=meter.name,reading_date=day,current_reading=110,reading_evidence='QA reading').insert().submit()
    args=dict(meter=meter.name,meter_reading=reading.name,lease=lease.name,billing_date=day,due_date=day,erp_revenue_account=rev.name if rev else 'unavailable',utility_charge_evidence='QA contract',tax_review_reason='QA no tax')
    if not rev:
        with pytest.raises(ValidationError,match='requires VeloraERP'):new_doc('Utility Bill',**args).insert()
        return
    from velora_erp.finance.engine import get_account_balance
    bill=new_doc('Utility Bill',**args,total_amount=999).insert().submit()
    assert bill.total_amount==125
    with pytest.raises(ValidationError,match='already billed'):new_doc('Utility Bill',**args).insert().submit()
    with pytest.raises(ValidationError):reading.cancel()
    reading.reload()
    inv=get_doc('Sales Invoice',get_list('Sales Invoice',filters={'source_doctype':'Utility Bill','source_document':bill.name},fields=['name'])[0]['name'])
    assert inv.docstatus==0 and get_account_balance(ar.name)==0
    inv.lines[0].rate=999
    with pytest.raises(ValidationError):inv.save()
    inv.reload(); inv.source_doctype=None; inv.source_document=None
    with pytest.raises(ValidationError):inv.save()
    inv.reload(); inv.submit(); assert get_account_balance(ar.name)==125 and get_account_balance(rev.name)==-125
    with pytest.raises(ValidationError):bill.cancel()
    bill.reload(); inv.cancel(); bill.cancel()
    for row in get_list('Utility Bill',filters={'meter_reading':reading.name,'docstatus':0},fields=['name']):
        get_doc('Utility Bill',row['name']).delete()
    reading.cancel()
    assert get_account_balance(ar.name)==0 and get_account_balance(rev.name)==0
