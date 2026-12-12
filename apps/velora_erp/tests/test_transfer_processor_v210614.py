from datetime import date
from decimal import Decimal as D
import pytest
import velora
from velora import new_doc, get_doc, db
from velora.exceptions import ValidationError
from velora.permissions import session_as
from test_cash_transactions import setup_cash, APPROVER
from velora_erp.finance.engine import get_account_balance
from velora_erp.finance.internal_transfers import counterpart
T=date.today()

def test_direct_processor(tmp_path):
    a,_,_=setup_cash(tmp_path)
    try:
        with session_as(APPROVER):
            proc=new_doc('Bank Transaction Processor',bank_account=a['1000'].name,currency='NGN',exchange_rate=1,import_reference='DIRECT-1',transactions=[dict(transaction_date=T,direction='Receipt',description='Interest',bank_reference='R1',amount=100,offset_account=a['4000'].name),dict(transaction_date=T,direction='Payment',description='Fee',bank_reference='P1',amount=20,offset_account=a['5000'].name)]).insert()
            proc.submit();proc.reload()
            assert proc.generated_count==2 and not proc.generated_batch
            r=get_doc('Receipt',proc.transactions[0].generated_document)
            p=get_doc('Payment',proc.transactions[1].generated_document)
            assert r.source_doctype==p.source_doctype=='Bank Transaction Processor'
            assert r.docstatus==p.docstatus==1
            assert get_account_balance(a['1000'].name)==D(80)
            proc.cancel(reason='Test cancellation')
            assert get_account_balance(a['1000'].name)==0
            assert get_doc('Receipt',r.name).docstatus==2
    finally: velora.shutdown()

def test_fx_transfer_counterpart(tmp_path):
    a,_,_=setup_cash(tmp_path)
    try:
        clearing=new_doc('Account',account_code='1999',account_name='Interbank Clearing',account_group='A',account_type='INTERBANK_CLEARING',allow_manual_posting=0).insert()
        bank2=new_doc('Account',account_code='1001',account_name='USD Bank',account_group='A',account_type='BANK',account_currency='USD',is_control_account=1,control_account_type='Bank',allow_manual_posting=0).insert()
        cfg=get_doc('Transaction Type','Internal Bank Transfer');cfg.default_account=clearing.name;cfg.save()
        with session_as(APPROVER):
            p=new_doc('Payment',payment_date=T,posting_date=T,purpose='Other Payment',transaction_type='Internal Bank Transfer',currency='NGN',exchange_rate=1,cash_account=a['1000'].name,payment_method='Bank Transfer',transfer_reference='FX1',external_reference='BANK-A',lines=[dict(account=clearing.name,amount=150000)]).insert();p.submit()
            with db.transaction(): data=counterpart('Payment',p.name)
            assert data['doctype']=='Receipt' and D(data['base_value'])==150000
            values=data['values'];values.update(cash_account=bank2.name,currency='USD',exchange_rate=1500,external_reference='BANK-B');values['lines'][0]['amount']=100
            r=new_doc('Receipt',**values).insert()
            with db.transaction(): assert counterpart('Payment',p.name)['name']==r.name
            with pytest.raises(ValidationError,match='already been posted'): new_doc('Receipt',**values).insert()
            r.submit()
            assert get_account_balance(clearing.name)==0
            from velora.reporting.runner import run_report
            report=run_report('Internal Bank Transfer Reconciliation',{})
            assert report.rows[0].values['status']=='Matched'
            assert report.rows[0].values['in_transit']==0
    finally: velora.shutdown()
