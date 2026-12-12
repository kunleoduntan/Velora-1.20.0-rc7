from datetime import date
from decimal import Decimal as D
import pytest
import velora
from velora import new_doc, get_doc, get_list
from velora.exceptions import ValidationError, LinkedDocumentsError
from velora.permissions import session_as
from velora.linked import cancel_all
from velora_erp.finance.engine import get_account_balance
from test_cash_transactions import setup_cash, MAKER, APPROVER, approve
from test_finance_workflow_v284 import install, act, HEAD
from test_invoice_settlement_v271 import _sales_invoice

T=date.today()

def bank_batch(a, rows, **kwargs):
    with session_as(MAKER):
        return new_doc('Batch Bank Transaction', bank_account=a['1000'].name, posting_date=T, currency='NGN', exchange_rate=1, transactions=rows, **kwargs).insert()

def bank_line(a, direction='Receipt', reference='R1', amount=100, **kwargs):
    return dict(transaction_date=T, direction=direction, description='Bank movement', offset_account=a['4000' if direction=='Receipt' else '5000'].name, amount=amount, reference=reference, **kwargs)

def gl_sources():
    return {r['source_doctype'] for r in get_list('Account Ledger Record', fields=['source_doctype'], limit=100, ignore_permissions=True)}

def test_canonical_bank_batch_and_cancel(tmp_path):
    a,c,s=setup_cash(tmp_path)
    try:
        invoice=_sales_invoice(a,c,200)
        line=bank_line(a,amount=80,party_type='Customer',party=c.name,invoice_reference=invoice.name,allocation_amount=80)
        line['offset_account']=a['1100'].name
        batch=approve(bank_batch(a,[line,bank_line(a,'Payment','P1',25,cash_purpose='Expense Payment',counterparty_name='Bank')]))
        assert batch.generated_count==2 and not batch.posting_batch
        receipt=get_doc('Receipt',batch.transactions[0].generated_document)
        payment=get_doc('Payment',batch.transactions[1].generated_document)
        assert receipt.docstatus==payment.docstatus==1 and receipt.posting_batch and payment.posting_batch
        assert receipt.source_document==payment.source_document==batch.name
        assert receipt.customer==c.name and payment.purpose=='Expense Payment'
        invoice.reload(); assert D(str(invoice.amount_settled))==D(80)
        assert get_account_balance(a['1000'].name)==D(55)
        assert 'Batch Bank Transaction' not in gl_sources()
        with session_as(APPROVER):
            batch.cancel(reason="Batch correction")
        invoice.reload(); assert D(str(invoice.amount_settled))==0
        assert get_account_balance(a['1000'].name)==0
    finally: velora.shutdown()

def test_workflow_stages_entire_batch_and_prevents_alteration(tmp_path):
    a,c,s=setup_cash(tmp_path)
    try:
        install('Receipt',roles=('Auditor',))
        batch=approve(bank_batch(a,[bank_line(a),bank_line(a,'Payment','P1',25)]))
        receipt=get_doc('Receipt',batch.transactions[0].generated_document)
        payment=get_doc('Payment',batch.transactions[1].generated_document)
        assert receipt.docstatus==payment.docstatus==0 and receipt.approval_status=='Pending'
        assert get_account_balance(a['1000'].name)==0
        with session_as(APPROVER):
            receipt.narration='changed'
            with pytest.raises(ValidationError,match='cannot be changed'): receipt.save()
            receipt.reload()
            with pytest.raises(ValidationError,match='workflow'): receipt.submit()
        act(receipt,'Approve',HEAD)
        with session_as(APPROVER):
            get_doc('Receipt',receipt.name).submit(); get_doc('Payment',payment.name).submit()
        assert get_account_balance(a['1000'].name)==D(75)
        staged=approve(bank_batch(a,[bank_line(a,reference='R2'),bank_line(a,'Payment','P2',25)]))
        pending=staged.transactions[0].generated_document
        with session_as(APPROVER): staged.cancel(reason='Archive staged output')
        assert not velora.db.exists('Receipt',pending)
        assert get_account_balance(a['1000'].name)==D(75)
    finally: velora.shutdown()

def test_batch_submission_rolls_back_and_duplicate_ref_rejected(tmp_path):
    a,c,s=setup_cash(tmp_path)
    try:
        invalid=bank_line(a,'Payment','P1',25); invalid['offset_account']=a['1000'].name
        batch=bank_batch(a,[bank_line(a),invalid])
        with session_as(APPROVER):
            with pytest.raises(ValidationError,match='different'): get_doc(batch.doctype,batch.name).submit()
        batch.reload(); assert batch.docstatus==0 and not batch.generated_count
        assert not get_list('Receipt',fields=['name'],limit=10,ignore_permissions=True)
        assert not gl_sources()
        approve(bank_batch(a,[bank_line(a)]))
        with pytest.raises(ValidationError,match='Already posted'): bank_batch(a,[bank_line(a)])
    finally: velora.shutdown()

def test_journal_batch_and_manual_general_journal(tmp_path):
    a,c,s=setup_cash(tmp_path)
    try:
        with session_as(MAKER):
            journal=new_doc('General Journal',voucher_date=T,posting_date=T,purpose='General Adjustment',currency='NGN',exchange_rate=1,narration='Manual',lines=[dict(account=a['5000'].name,debit=30),dict(account=a['4000'].name,credit=30)]).insert()
            batch=new_doc('Journal Entry Voucher',title='Batch',voucher_date=T,posting_date=T,currency='NGN',exchange_rate=1,narration='Batch',lines=[dict(trans_date=T,transaction_description='Row one',account_type='Account GL',party=a['5000'].name,trans_effect='Debit',amount=50,corresponding_account=a['4000'].name),dict(trans_date=T,transaction_description='Row two',account_type='Account GL',party=a['5000'].name,trans_effect='Debit',amount=25,corresponding_account=a['4000'].name)]).insert()
        approve(journal); batch=approve(batch)
        assert batch.generated_count==2 and batch.total_debit==batch.total_credit==D(75) and batch.difference==0
        for line in batch.lines:
            child=get_doc('General Journal',line.generated_document)
            assert child.docstatus==1 and child.source_document==batch.name and child.total_debit==child.total_credit==line.amount
        assert gl_sources()=={'General Journal'} and get_account_balance(a['5000'].name)==D(105)
    finally: velora.shutdown()

def test_individual_correction_control_and_transfer(tmp_path):
    from velora.document.amend import copy_values
    a,c,s=setup_cash(tmp_path)
    try:
        batch=approve(bank_batch(a,[bank_line(a),bank_line(a,'Payment','P1',25)]))
        payment=get_doc('Payment',batch.transactions[1].generated_document)
        receipt=get_doc('Receipt',batch.transactions[0].generated_document)
        with session_as(APPROVER):
            payment.cancel(reason='Wrong amount')
            assert get_account_balance(a['1000'].name)==D(100)
            values=copy_values('Payment',payment.name,'amend')['values']
            values['lines'][0]['amount']=30
            corrected=new_doc('Payment',**values).insert()
            corrected.submit()
            assert corrected.amended_from==payment.name and corrected.source_document==batch.name
            assert get_account_balance(a['1000'].name)==D(70)
            assert get_doc('Receipt',receipt.name).docstatus==1
            batch.reload(); batch.cancel(reason='Cancel remaining batch')
        assert get_account_balance(a['1000'].name)==0
        assert get_doc('Payment',corrected.name).docstatus==2
        assert not get_list('Account Ledger Record',fields=['name'],limit=100,ignore_permissions=True)
        with pytest.raises(ValidationError,match='Direct manual posting'):
            new_doc('General Journal',voucher_date=T,posting_date=T,purpose='General Adjustment',currency='NGN',exchange_rate=1,narration='Manual',lines=[dict(account=a['1100'].name,debit=30,party_type='Customer',party=c.name),dict(account=a['4000'].name,credit=30)]).insert()
        clearing=new_doc('Account',account_code='1999',account_name='Interbank Clearing',account_group='A',account_type='INTERBANK_CLEARING',allow_manual_posting=0).insert()
        bank2=new_doc('Account',account_code='1001',account_name='Second Bank',account_group='A',account_type='BANK',is_control_account=1,control_account_type='Bank',allow_manual_posting=0).insert()
        cfg=get_doc('Transaction Type','Internal Bank Transfer'); cfg.default_account=clearing.name; cfg.save()
        def side(kind, bank, ref, amount=70):
            return new_doc(kind,**{('payment_date' if kind=='Payment' else 'receipt_date'):T},posting_date=T,purpose='Other '+kind,transaction_type='Internal Bank Transfer',currency='NGN',exchange_rate=1,cash_account=bank,payment_method='Bank Transfer',external_reference=ref,narration='Transfer',lines=[dict(account=clearing.name,amount=amount)]).insert()
        debit=approve(side('Payment',a['1000'].name,'transfer-001'))
        assert get_account_balance(clearing.name)==D(70)
        with pytest.raises(ValidationError,match='already been posted'):
            approve(side('Payment',bank2.name,' TRANSFER-001 '))
        with pytest.raises(ValidationError,match='same currency'):
            approve(side('Receipt',bank2.name,'transfer-001',60))
        credit=side('Receipt',bank2.name,'DEST-BANK-REF'); credit.transfer_reference='TRANSFER-001'; credit.save(); credit=approve(credit)
        from velora.reporting.runner import run_report
        from velora.reporting.service import export_report
        report=run_report('Internal Bank Transfer Reconciliation',{})
        assert len(report.rows)==1 and report.rows[0].values['status']=='Matched'
        assert report.rows[0].values['receipt_reference']=='DEST-BANK-REF'
        data, name=export_report('Internal Bank Transfer Reconciliation',{})
        assert data[:2]==b'PK' and name.endswith('.xlsx')
        assert get_account_balance(clearing.name)==0
        assert get_account_balance(a['1000'].name)==D(-70)
        assert get_account_balance(bank2.name)==D(70)
        with pytest.raises(ValidationError,match='only be used'):
            new_doc('Receipt',receipt_date=T,posting_date=T,purpose='Other Receipt',currency='NGN',exchange_rate=1,cash_account=bank2.name,narration='Invalid',payment_method='Bank Transfer',lines=[dict(account=clearing.name,amount=5)]).insert()
    finally: velora.shutdown()


def test_batch_monitor_independent_amendment(tmp_path):
    from velora.document.amend import copy_values
    from velora.reporting.runner import run_report
    from velora.reporting.service import export_report
    a,c,s=setup_cash(tmp_path)
    try:
        batch=approve(bank_batch(a,[bank_line(a),bank_line(a,'Payment','P1',25)]))
        payment=get_doc('Payment',batch.transactions[1].generated_document)
        with session_as(APPROVER):
            payment.cancel(reason='Wrong amount')
            values=copy_values('Payment',payment.name,'amend')['values']
            values['lines'][0]['amount']=30
            corrected=new_doc('Payment',**values).insert(); corrected.submit()
        filters={'batch_type':batch.doctype,'batch_name':batch.name}
        report=run_report('Batch Posting Monitor',filters)
        rows={r.values['voucher']:r.values for r in report.rows}
        assert rows[payment.name]['status']=='Cancelled' and rows[payment.name]['debit']==0
        assert rows[corrected.name]['amended_from']==payment.name and rows[corrected.name]['debit']==D(30)
        assert sum(r['debit'] for r in rows.values())==D(130)
        assert not any(r['exception'] for r in rows.values())
        data,name=export_report('Batch Posting Monitor',filters)
        assert data[:2]==b'PK' and name.endswith('.xlsx')
    finally: velora.shutdown()


def test_batch_bank_excel_roundtrip(tmp_path):
    from velora import dataimport as di
    a,c,s=setup_cash(tmp_path)
    try:
        original=bank_line(a, amount=125, reference="RESTORE-001")
        data,name,_=di.grid_export("Bank Transaction Line", [original])
        result=di.grid_parse("Bank Transaction Line",data,name)
        assert not result["errors"] and not result["unknown"]
        batch=bank_batch(a,result["rows"])
        assert batch.transactions[0].reference=="RESTORE-001"
        assert D(str(batch.transactions[0].amount))==D(125)
        assert batch.docstatus==0
        assert get_account_balance(a['1000'].name)==0
    finally: velora.shutdown()


def test_processor_series_collision_and_duplicate_reference(tmp_path):
    from velora.settings import set_setting
    from velora.exceptions import DuplicateEntryError
    a,c,s=setup_cash(tmp_path)
    try:
        set_setting("naming.rules", {"Bank Transaction Processor":"BTP-.YY.-.####"})
        prefix=f"BTP-{T:%y}-"
        def processor(ref, **kw):
            return new_doc("Bank Transaction Processor", bank_account=a['1000'].name,currency="NGN",exchange_rate=1,import_reference=ref,transactions=[dict(transaction_date=T,direction="Receipt",description="Bank movement",bank_reference=ref,amount=100,offset_account=a['4000'].name)],**kw).insert()
        with session_as(MAKER):
            processor("RESTORED",name=prefix+"0001")
            assert processor("NEW").name==prefix+"0002"
            with pytest.raises(DuplicateEntryError,match="Import Reference"):
                processor("NEW")
    finally: velora.shutdown()
