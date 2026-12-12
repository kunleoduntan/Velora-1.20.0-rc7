"""Real native ERP transaction and ledger regression for linked procurement."""
from datetime import date
from decimal import Decimal as D
import pytest
import velora
from velora import new_doc, get_doc, get_list, session_as, Session
from velora.exceptions import ValidationError
from velora_erp.setup import after_install
from velora.reporting.runner import run_report


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setenv('VELORA_CHART','blank')
    velora.configure(db_url=f'sqlite:///{tmp_path / "integration.db"}',apps=['velora_notify','velora_search','velora_erp','velora_projectone','velora_governmentone'],developer_mode=True)
    velora.init(); velora.migrate()
    with session_as(Session('Administrator',frozenset({'System Manager'}))):
        after_install()
        yield
    velora.shutdown()


def test_native_procurement_payment_and_cancellation(site):
    today=date.today(); year=today.year
    fy=new_doc('Financial Year',year_name=f'FY{year}',start_date=date(year,1,1),end_date=date(year,12,31),status='Open').insert()
    new_doc('Financial Period',period_name=f'FY{year}-P01',financial_year=fy.name,period_number=1,start_date=date(year,1,1),end_date=date(year,12,31),status='Open').insert()
    for code,label,root in [('GA','Assets','Asset'),('GL','Liabilities','Liability'),('GX','Expense','Expense')]:
        new_doc('Account Group',group_code=code,group_name=label,root_type=root,is_group=0).insert()
    bank=new_doc('Account',account_code='1000',account_name='Bank',account_group='GA',account_type='BANK',is_control_account=1,control_account_type='Bank',allow_manual_posting=1).insert()
    payable=new_doc('Account',account_code='2100',account_name='Payable',account_group='GL',account_type='PAYABLE',is_control_account=1,control_account_type='Payables',requires_party=1,allow_manual_posting=1).insert()
    expense=new_doc('Account',account_code='5000',account_name='Expense',account_group='GX',account_type='OPERATING_EXPENSE',allow_manual_posting=1).insert()
    new_doc('Supplier Group',group_code='SG',group_name='Suppliers',is_group=0).insert()
    supplier=new_doc('Supplier',supplier_code='S001',supplier_name='Supply Co',supplier_group='SG',supplier_type='Company',control_account=payable.name).insert()
    g=new_doc('Government',government_name='Test State',government_code='GOV',tier='State',country='Nigeria',currency='NGN').insert()
    m=new_doc('MDA',mda_name='Test MDA',mda_code='MDA',government=g.name).insert()
    call=new_doc('Budget Call',title='Budget call',fiscal_year=fy.name,issued_on=date(year,1,1),submission_deadline=date(year,1,1)).insert().submit()
    refs=dict(fiscal_year=fy.name,mda=m.name,budget_call=call.name)
    new_doc('Budget Ceiling',ceiling_type='Total',amount=100,**refs).insert().submit()
    b=new_doc('MDA Budget',budget_type='Original',**refs); b.append('lines',{'account':expense.name,'amount':100}); b.insert().submit()
    a=new_doc('Appropriation',title='Act',fiscal_year=fy.name,appropriation_type='Original',approval_date=date(year,1,1),approved_by='Assembly',approval_reference='ACT'); a.append('budgets',{'mda_budget':b.name}); a.insert().submit()
    for v,ch in [(100,'Spending Authority'),(30,'Cash')]:
        r=new_doc('Budget Release',fiscal_year=fy.name,release_date=date(year,1,1),release_channel=ch,release_type='Warrant',issuing_authority='Treasury',reference='WARRANT'); r.append('lines',{'mda':m.name,'account':expense.name,'amount':v}); r.insert().submit()
    po=new_doc('Purchase Order',document_date=today,party=supplier.name,currency='NGN',exchange_rate=1,lines=[{'description':'Service','quantity':2,'rate':25}]).insert()
    c=new_doc('Commitment',fiscal_year=fy.name,commitment_date=today,mda=m.name,account=expense.name,amount=50,description='Service',supplier=supplier.name,purchase_order_reference=po.name).insert()
    with pytest.raises(ValidationError,match='Submit the linked'):
        po.submit()
    c.submit(); po.reload(); po.submit()
    with pytest.raises(ValidationError,match='Cancel the linked'):
        c.cancel()
    with pytest.raises(ValidationError,match='native ERP lifecycle'):
        new_doc('Budget Obligation',fiscal_year=fy.name,commitment=c.name,obligation_date=today,amount=1,reason='manual',evidence_reference='MANUAL').insert()
    def pos():
        return run_report('Government Budget Position',{'fiscal_year':fy.name}).rows[0].values
    assert pos()['committed']==D(50)
    def invoice(qty,rate=25):
        return new_doc('Purchase Invoice',invoice_date=today,posting_date=today,due_date=today,party=supplier.name,currency='NGN',exchange_rate=1,source_doctype='Purchase Order',source_document=po.name,narration='Service invoice',lines=[{'source_line':po.lines[0].name,'description':'Service','quantity':qty,'rate':rate,'account':expense.name}]).insert()
    inv1=invoice(1).submit(); inv2=invoice(1).submit()
    assert pos()['committed']==0 and pos()['obligated']==50
    assert get_doc('Purchase Invoice',inv1.name).posting_batch
    def payment(inv,v):
        return new_doc('Payment',payment_date=today,posting_date=today,purpose='Supplier Payment',currency='NGN',exchange_rate=1,cash_account=bank.name,narration='Settlement',lines=[{'account':payable.name,'party_type':'Supplier','party':supplier.name,'description':'Settlement','amount':v,'invoice_reference':inv.name,'allocation_amount':v}]).insert()
    p1=payment(inv1,25).submit()
    assert pos()['paid']==25 and pos()['obligated']==25
    with pytest.raises(ValidationError,match='Budget or cash limit exceeded'):
        payment(inv2,10).submit()
    assert pos()['paid']==25 and get_doc('Purchase Invoice',inv2.name).amount_settled==0
    extra=new_doc('Budget Release',fiscal_year=fy.name,release_date=today,release_channel='Cash',release_type='Warrant',issuing_authority='Treasury',reference='WARRANT-2'); extra.append('lines',{'mda':m.name,'account':expense.name,'amount':20}); extra.insert().submit()
    p2=payment(inv2,10).submit(); assert pos()['paid']==35
    with pytest.raises(ValidationError): extra.cancel()
    p2.cancel(); extra.reload(); extra.cancel(); assert pos()['paid']==25
    detail=run_report('Government Commitment Balance',{'fiscal_year':fy.name}).rows[0].values
    assert detail['obligated']==50 and detail['paid']==25 and detail['outstanding']==0
    with pytest.raises(ValidationError): inv1.reload(); inv1.cancel()
    p1.reload(); p1.cancel()
    assert pos()['paid']==0 and pos()['obligated']==50
    inv1.reload(); inv1.cancel(); inv2.reload(); inv2.cancel()
    assert pos()['committed']==50 and pos()['obligated']==0
    po.reload(); po.cancel(); c.reload(); c.cancel(); assert pos()['committed']==0


def test_native_revenue_remittance_and_treasury_pair(site):
    today=date.today(); year=today.year
    fy=new_doc('Financial Year',year_name=f'FY{year}',start_date=date(year,1,1),end_date=date(year,12,31),status='Open').insert()
    new_doc('Financial Period',period_name=f'FY{year}-P01',financial_year=fy.name,period_number=1,start_date=date(year,1,1),end_date=date(year,12,31),status='Open').insert()
    for code,label,root in [('GA','Assets','Asset'),('GI','Income','Income'),('GX','Expense','Expense')]:
        new_doc('Account Group',group_code=code,group_name=label,root_type=root,is_group=0).insert()
    bank=new_doc('Account',account_code='1000',account_name='Collection Bank',account_group='GA',account_type='BANK',is_control_account=1,control_account_type='Bank',allow_manual_posting=1).insert()
    main=new_doc('Account',account_code='1001',account_name='Main Treasury Bank',account_group='GA',account_type='BANK',is_control_account=1,control_account_type='Bank',allow_manual_posting=1).insert()
    clearing=new_doc('Account',account_code='1002',account_name='Interbank Clearing',account_group='GA',account_type='INTERBANK_CLEARING',allow_manual_posting=0).insert()
    income=new_doc('Account',account_code='4000',account_name='Fee Income',account_group='GI',account_type='REVENUE',allow_manual_posting=1).insert()
    expense=new_doc('Account',account_code='5000',account_name='Agent Fees',account_group='GX',account_type='OPERATING_EXPENSE',allow_manual_posting=1).insert()
    tx=get_doc('Transaction Type','Internal Bank Transfer'); tx.default_account=clearing.name; tx.save()
    g=new_doc('Government',government_name='Test State',government_code='GOV',tier='State',country='Nigeria',currency='NGN',max_remittance_deduction_percent=10).insert()
    m=new_doc('MDA',mda_name='Revenue MDA',mda_code='MDA',government=g.name).insert()
    t1=new_doc('Treasury Account',account=bank.name,account_role='Collection',mda=m.name).insert()
    t2=new_doc('Treasury Account',account=main.name,account_role='Main').insert()
    def receipt(ref,gross,deduct=0):
        lines=[{'account':income.name,'entry_side':'Credit','amount':gross,'description':'Actual fee revenue'}]
        if deduct: lines.append({'account':expense.name,'entry_side':'Debit','amount':deduct,'description':'Actual collection fees withheld'})
        return new_doc('Receipt',receipt_date=today,posting_date=today,purpose='Other Income',currency='NGN',exchange_rate=1,cash_account=bank.name,narration='Collection',external_reference=ref,lines=lines).insert()
    def authorise(doc,dt='Revenue Receipt'):
        return new_doc(dt,fiscal_year=fy.name,mda=m.name,treasury_account=t1.name,receipt_reference=doc.name,approval_reference='AUTH-'+doc.name,reason='Actual revenue collection').insert()
    direct=receipt('BANK-1',100); direct_auth=authorise(direct)
    with pytest.raises(ValidationError,match='Submit government revenue'):
        direct.submit()
    direct_auth.submit(); direct.reload(); direct.submit()
    with pytest.raises(ValidationError,match='Duplicate collection reference'):
        authorise(receipt('BANK-1',100)).submit()
    with pytest.raises(ValidationError,match='configured government deduction cap'):
        authorise(receipt('BANK-CAP',100,11),'Revenue Remittance')
    remit=receipt('BANK-2',100,10); remit_auth=authorise(remit,'Revenue Remittance').submit(); remit.reload(); remit.submit()
    assert remit_auth.gross_amount==100 and remit_auth.deductions_total==10 and remit_auth.net_amount==90
    from velora_erp.finance.engine import get_account_balance
    assert get_account_balance(bank.name)==190 and get_account_balance(income.name)==-200 and get_account_balance(expense.name)==10
    def statement(name):
        return {r.values['label']:r.values['amount'] for r in run_report(name,{'fiscal_year':fy.name}).rows}
    assert statement('Government Financial Position')['Reconciliation difference']==0
    assert statement('Government Financial Position')['Net assets']==190
    assert statement('Government Financial Performance')['Surplus / (deficit)']==190
    revenue=run_report('Government Revenue Performance',{'fiscal_year':fy.name,'mda':m.name}).rows[0].values
    assert revenue['actual']==200 and revenue['estimate']==0
    deductions=run_report('Government Remittance Deductions',{'fiscal_year':fy.name}).rows[0].values
    assert deductions['deduction']==10 and deductions['status']=='Budget breach' and deductions['budget_remaining']==-10
    budget=run_report('Government Budget Position',{'fiscal_year':fy.name}).rows[0].values
    assert budget['remittance_deductions']==10 and budget['available']==-10
    def transfer_doc(ref,value):
        return new_doc('Treasury Transfer',fiscal_year=fy.name,posting_date=today,purpose='Sweep to Main Account',from_account=t1.name,to_account=t2.name,amount=value,transfer_reference=ref,approval_reference='SWEEP-1',reason='Sweep actual revenue to main account').insert()
    def leg(dt,ref,value,account):
        return new_doc(dt,**{('payment_date' if dt=='Payment' else 'receipt_date'):today},posting_date=today,purpose='Other '+dt,transaction_type='Internal Bank Transfer',transfer_reference=ref,currency='NGN',exchange_rate=1,cash_account=account,payment_method='Bank Transfer',narration='Treasury sweep',lines=[{'account':clearing.name,'entry_side':'Debit' if dt=='Payment' else 'Credit','amount':value,'description':'Native clearing'}]).insert()
    auth=transfer_doc('SWEEP-1',150).submit()
    incoming=leg('Receipt','SWEEP-1',150,main.name)
    with pytest.raises(ValidationError,match='outgoing native Payment'):
        incoming.submit()
    outgoing=leg('Payment','SWEEP-1',150,bank.name).submit()
    report=run_report('Government Treasury Transfer Reconciliation',{'fiscal_year':fy.name}).rows[0].values
    assert report['status']=='Awaiting Receipt' and report['in_transit']==150
    incoming.reload(); incoming.submit()
    report=run_report('Government Treasury Transfer Reconciliation',{'fiscal_year':fy.name}).rows[0].values
    assert report['status']=='Matched' and report['in_transit']==0
    assert get_account_balance(bank.name)==40 and get_account_balance(main.name)==150 and get_account_balance(clearing.name)==0
    with pytest.raises(ValidationError,match='already been swept'):
        direct.reload(); direct.cancel()
    with pytest.raises(ValidationError,match='cancel both matched bank legs'):
        incoming.reload(); incoming.cancel()
    auth.reload(); auth.cancel()
    assert get_doc('Payment',outgoing.name).docstatus==2 and get_doc('Receipt',incoming.name).docstatus==2
    assert get_account_balance(bank.name)==190 and get_account_balance(main.name)==0 and get_account_balance(clearing.name)==0
    assert not run_report('Government Treasury Transfer Reconciliation',{'fiscal_year':fy.name}).rows
    remit.reload(); remit.cancel(); remit_auth.reload(); remit_auth.cancel()
    direct.reload(); direct.cancel(); direct_auth.reload(); direct_auth.cancel()
    assert get_account_balance(bank.name)==0 and get_account_balance(income.name)==0 and get_account_balance(expense.name)==0
    assert not run_report('Government Revenue Performance',{'fiscal_year':fy.name,'mda':m.name}).rows
    assert not run_report('Government Remittance Deductions',{'fiscal_year':fy.name}).rows
