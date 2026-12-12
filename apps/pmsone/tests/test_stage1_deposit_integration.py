import pytest
from velora import new_doc,get_doc,get_list,Session,session_as
from velora.exceptions import ValidationError
from velora.reporting.runner import run_report
from velora.reporting.service import export_report
from test_erp_integration import integrated_hotel
from test_front_office import book,D
from test_hospitality import current,checkin,audit,charges,submit


def test_deposit_application_refund_and_reversal(integrated_hotel):
    from velora_erp.finance.engine import get_account_balance
    h,ar,revenue,customer=integrated_hotel
    current(h);b=book(h);checkin(h,b);audit(h)
    new_doc('Account Group',group_code='PMSADV',group_name='Advances',root_type='Liability',is_group=0).insert()
    adv=new_doc('Account',account_code='2100',account_name='Guest Advance',account_group='PMSADV',account_type='CUSTOMER_ADVANCE',requires_party=1).insert()
    customer.advance_account=adv.name;customer.save()
    cash=new_doc('Account',account_code='1000',account_name='Hotel Cash',account_group='PMSASSET',account_type='BANK',is_control_account=1,control_account_type='Bank').insert()
    r=submit('Receipt',receipt_date=D,posting_date=D,purpose='Customer Advance',currency='NGN',exchange_rate=1,payment_method='Cash',cash_account=cash.name,narration='Guest advance',lines=[dict(account=adv.name,entry_side='Credit',amount=150,party_type='Customer',party=customer.name)])
    submit('PMS Guest Deposit',property=h[0],reservation=b.name,erp_receipt=r.name,evidence='Receipt verified')
    with pytest.raises(ValidationError,match='linked PMS deposit receipt'):
        r.cancel(reason='Attempt to remove unused deposit')
    assert r.reload().docstatus==1
    request=submit('PMS Billing Request',property=h[0],reservation=b.name,charge_reference=charges(b)[0]['name'],erp_revenue_account=revenue.name,invoice_date=D,due_date=D,tax_treatment='Reviewed No Tax',tax_review_reason='QA')
    inv=get_doc('Sales Invoice',get_list('Sales Invoice',filters={'source_doctype':request.doctype,'source_document':request.name},fields=['name'])[0]['name']).submit()
    outside=submit('Sales Invoice',party=customer.name,currency='NGN',exchange_rate=1,invoice_date=D,posting_date=D,due_date=D,narration='Independent sale',lines=[dict(account=revenue.name,description='Independent sale',amount=50,quantity=1,rate=50)])
    wrong=new_doc('Unapplied Settlement',receipt=r.name,sales_invoice=outside.name,settlement_date=D,amount=10,narration='Wrong source').insert()
    with pytest.raises(ValidationError,match='own reservation'):wrong.submit()
    wrong.delete()
    a=submit('Unapplied Settlement',receipt=r.name,sales_invoice=inv.name,settlement_date=D,amount=100,narration='Apply verified guest deposit')
    p=submit('Payment',payment_date=D,posting_date=D,purpose='Customer Refund',refund_receipt=r.name,currency='NGN',exchange_rate=1,cash_account=cash.name,narration='Return unused advance',party_type='Customer',customer=customer.name,amount=50)
    assert inv.reload().amount_settled==100
    assert get_account_balance(adv.name)==0 and get_account_balance(cash.name)==100
    def report():return run_report('PMS Deposit Evidence',{'property':h[0]}).rows[0].values
    result=report();assert (result['applied'],result['refunded'],result['residual'])==(100,50,0),result
    with session_as(Session('desk',frozenset({'PMSOne Front Desk'}))):
        restricted=report();assert restricted['applied'] is None and restricted['residual'] is None
    p.cancel(reason='Correct refund');a.cancel(reason='Correct application')
    assert inv.reload().amount_settled==0 and get_account_balance(adv.name)==-150 and get_account_balance(cash.name)==150
    result=report();assert (result['applied'],result['refunded'],result['residual'])==(0,0,150),result
    with pytest.raises(ValidationError):r.cancel(reason='Do not erase deposit')
    content,_=export_report('PMS Deposit Evidence',{'property':h[0]});assert content.startswith(b'PK')
