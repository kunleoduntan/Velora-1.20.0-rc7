from datetime import date, timedelta
from decimal import Decimal as D
import pytest
import velora
from velora import get_doc, get_list, new_doc, db
from velora.exceptions import PermissionDenied, ValidationError
from velora.permissions import session_as, Session
from velora.db.tables import get_table
from sqlalchemy import update
from velora_erp.investments.effective_interest import schedule
from velora_erp.finance.posting_integrity import audit
from test_cash_transactions import setup_cash, MAKER, APPROVER, approve
from test_investments_v282 import setup_inv, fd

T=date.today()


def test_eir_math():
    s=date(2025,1,1); m=s+timedelta(days=365)
    rate,rows=schedule(s,1000,[(m,1100)])
    assert abs(rate-D('.1'))<D('1e-15') and rows[-1]['closing']==0
    rate,rows=schedule(s,1000,[(s,100),(m,1000)])
    assert abs(rate-D(1)/9)<D('1e-15') and rows[0]['closing']==900 and rows[-1]['income']==100
    rate,rows=schedule(s,1000,[(s,30),(s+timedelta(days=150),40),(m,1070)])
    assert sum(r['income'] for r in rows)==140 and rows[-1]['closing']==0
    rate,rows=schedule(s,1000,[(m,900)])
    assert abs(rate+D('.1'))<D('1e-15') and rows[-1]['income']==-100
    with pytest.raises(ValueError): schedule(s,1000,[(s,1000),(m,1000)])


def test_eir_report_and_integrity_audit(tmp_path):
    a,_=setup_inv(tmp_path)
    try:
        inv=fd(a,payment_mode='Upfront and Maturity',upfront_interest_percent=40)
        from velora.reporting.runner import run_report
        from velora.reporting.service import export_report
        f={'investment':inv.name}
        report=run_report('Investment Effective Interest Schedule',f)
        assert report.rows[-1].values['closing']==0
        assert sum(r.values['income'] for r in report.rows)==inv.expected_gross_income
        assert export_report('Investment Effective Interest Schedule',f)[0][:2]==b'PK'
        assert not audit()
        assert export_report('Posting Integrity Audit',{'exceptions_only':0})[0][:2]==b'PK'
        t=get_table('Account Ledger Record')
        with db.transaction() as conn:
            conn.execute(update(t).where(t.c.source_name==inv.name,t.c.account==a['1500'].name).values(base_debit=999))
        assert any('Ledger values differ' in r['detail'] for r in audit())
        assert any('Unbalanced' in r['detail'] for r in audit())
        with session_as(Session('other@example.test',frozenset({'Finance Manager'}))):
            with pytest.raises(PermissionDenied): audit()
    finally: velora.shutdown()


def test_existing_match_does_not_generate_or_cancel_original(tmp_path):
    a,_,_=setup_cash(tmp_path)
    try:
        with session_as(MAKER):
            voucher=new_doc('Receipt',receipt_date=T,posting_date=T,purpose='Other Income',currency='NGN',exchange_rate=1,cash_account=a['1000'].name,external_reference='EXACT-ABC',narration='Interest',lines=[dict(account=a['4000'].name,amount=100,description='Interest')]).insert()
        voucher=approve(voucher)
        def processor(ref):
            with session_as(MAKER):
                return new_doc('Bank Transaction Processor',bank_account=a['1000'].name,currency='NGN',exchange_rate=1,import_reference=ref,match_existing_vouchers=1,transactions=[dict(transaction_date=T,direction='Receipt',description='Interest',bank_reference='exact-abc',amount=100)]).insert()
        p=processor('MATCH-1')
        assert p.matched_count==1 and p.exception_count==0 and p.total_receipts==100
        p=approve(p)
        assert p.generated_count==0 and p.transactions[0].matched_document==voucher.name
        assert len(get_list('Receipt',fields=['name']))==1
        q=processor('MATCH-2'); assert q.matched_count==0 and q.exception_count==1
        with session_as(APPROVER): p.cancel(reason='Wrong statement import')
        voucher.reload(); assert voucher.docstatus==1 and voucher.posting_batch
        q.reload(); q.save(ignore_permissions=True); assert q.matched_count==1
    finally: velora.shutdown()


def test_advanced_coding_rule_scope(tmp_path):
    a,_,_=setup_cash(tmp_path)
    try:
        rule=new_doc('Bank Transaction Coding Rule',priority=1,match_field='Description',match_operator='Contains',match_text='interest',direction='Receipt',offset_account=a['4000'].name,bank_gl_account=a['1000'].name,currency='NGN',minimum_amount=50,maximum_amount=200,cash_purpose='Other Income').insert(ignore_permissions=True)
        p=new_doc('Bank Transaction Processor',bank_account=a['1000'].name,currency='NGN',exchange_rate=1,import_reference='RULE',transactions=[dict(transaction_date=T,direction='Receipt',description='Interest',bank_reference='rule-1',amount=100),dict(transaction_date=T,direction='Receipt',description='Interest',bank_reference='rule-2',amount=300)]).insert(ignore_permissions=True)
        assert p.transactions[0].offset_account==a['4000'].name and p.transactions[0].cash_purpose=='Other Income'
        assert p.transactions[1].processing_status=='Exception'
        assert p.exception_count==1
    finally: velora.shutdown()


def test_partly_allocated_fx_receipt(tmp_path):
    from test_fx_settlement import _world, _sales_invoice
    from velora_erp.finance.engine import get_account_balance
    a,c,s,gain,loss=_world(tmp_path)
    try:
        inv=_sales_invoice(a,c,amount=1000,rate=1500)
        with session_as(MAKER):
            r=new_doc('Receipt',receipt_date=T,posting_date=T,purpose='Customer Receipt',currency='USD',exchange_rate=1600,cash_account=a['1000'].name,narration='Part unapplied',lines=[dict(account=a['1100'].name,amount=1200,party_type='Customer',party=c.name,invoice_reference=inv.name,allocation_amount=1000)]).insert()
        approve(r)
        assert get_account_balance(a['1100'].name)==D(-320000)
        assert get_account_balance(gain.name)==D(-100000)
        inv.reload(); assert inv.amount_settled==1000
    finally: velora.shutdown()


def test_integrity_snapshot_opt_in(tmp_path,monkeypatch):
    from velora_erp.finance import reconciliation_history as history, reconciliation_monitor as monitor, posting_integrity
    a,_,_=setup_cash(tmp_path)
    try:
        setting=get_doc('Finance Settings',get_list('Finance Settings',fields=['name'],limit=1)[0]['name'])
        setting.include_posting_integrity=1; setting.save(ignore_permissions=True)
        monkeypatch.setattr(monitor,'run',lambda: [dict(scope='Receivables',account=a['1100'].name,basis='Test',currency='NGN',status='Reconciled',detail='Test',source_balance=0,gl_balance=0,difference=0)])
        issues=[{'detail':'Test corruption'}]
        monkeypatch.setattr(posting_integrity,'audit',lambda:issues)
        snap=history.capture_now(); row=next(r for r in snap.observations if r['basis']=='Posting integrity audit')
        key=history.identity(row); assert row['status']=='Exception' and get_doc(history.CASE,key).status=='Open'
        issues.clear(); snap2=history.capture_now(); assert get_doc(history.CASE,key).status=='Reconciled'
        assert snap.name!=snap2.name
    finally: velora.shutdown()


def test_multiple_offset_bank_processor(tmp_path):
    from velora_erp.finance.engine import get_account_balance
    a,_,_=setup_cash(tmp_path)
    try:
        with session_as(MAKER):
            p=new_doc('Bank Transaction Processor',bank_account=a['1000'].name,currency='NGN',exchange_rate=1,import_reference='SPLIT',transactions=[dict(transaction_date=T,direction='Receipt',description='Interest net of bank charge',bank_reference='SPLIT1',amount=95,cash_purpose='Other Receipt')],offset_allocations=[dict(bank_reference='SPLIT1',account=a['4000'].name,entry_side='Credit',amount=100),dict(bank_reference='SPLIT1',account=a['5000'].name,entry_side='Debit',amount=5)]).insert()
        p=approve(p)
        v=get_doc('Receipt',p.transactions[0].generated_document)
        assert v.docstatus==1 and len(v.lines)==2 and v.total_amount==95
        assert get_account_balance(a['1000'].name)==95 and get_account_balance(a['4000'].name)==-100 and get_account_balance(a['5000'].name)==5
        with session_as(APPROVER): p.cancel(reason='Cancel split statement')
        assert get_account_balance(a['1000'].name)==0
    finally: velora.shutdown()


def test_multiple_offset_manual_batch_and_invalid_total(tmp_path):
    from velora_erp.finance.engine import get_account_balance
    a,_,_=setup_cash(tmp_path)
    try:
        vals=dict(bank_account=a['1000'].name,posting_date=T,currency='NGN',exchange_rate=1,transactions=[dict(transaction_date=T,direction='Payment',description='Split expense',reference='SPLIT2',amount=100,cash_purpose='Other Payment')],offset_allocations=[dict(bank_reference='SPLIT2',account=a['5000'].name,entry_side='Debit',amount=80),dict(bank_reference='SPLIT2',account=a['5000'].name,entry_side='Debit',amount=10)])
        with session_as(MAKER):
            with pytest.raises(ValidationError,match='exactly equal'): new_doc('Batch Bank Transaction',**vals).insert()
            vals['offset_allocations'][1]['amount']=20
            p=new_doc('Batch Bank Transaction',**vals).insert()
        p=approve(p); v=get_doc('Payment',p.transactions[0].generated_document)
        assert v.docstatus==1 and v.total_amount==100 and len(v.lines)==2
        assert get_account_balance(a['1000'].name)==-100
    finally: velora.shutdown()
