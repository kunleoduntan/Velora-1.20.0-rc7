from datetime import date
from decimal import Decimal as D
import pytest
import velora
from velora import new_doc, get_doc, get_list
from velora.permissions import session_as, Session
from velora.exceptions import PermissionDenied
from velora_erp.finance.reconciliation_monitor import run, run_daily
from velora_erp.finance.bank_matching import match
from test_cash_transactions import setup_cash, approve, MAKER
from test_invoice_settlement_v271 import _sales_invoice, _purchase_invoice
from test_investments_v282 import setup_inv, fd, post, make_tx, JAN1


def test_current_control_scan_invoice_and_unallocated_receipt(tmp_path, monkeypatch):
    a,c,s=setup_cash(tmp_path)
    try:
        _sales_invoice(a,c,200)
        result=run('Receivables')
        row=next(r for r in result if r['account']==a['1100'].name and r['source_balance'] is not None)
        assert row['source_balance']==row['gl_balance']==D(200)
        assert row['status']=='Review'
        with session_as(MAKER):
            receipt=new_doc('Receipt',receipt_date=date.today(),posting_date=date.today(),purpose='Customer Receipt',currency='NGN',exchange_rate=1,cash_account=a['1000'].name,narration='Unallocated receipt',lines=[{'account':a['1100'].name,'amount':50,'party_type':'Customer','party':c.name,'description':'Unallocated receipt'}]).insert()
        approve(receipt)
        row=next(r for r in run('Receivables') if r['status']=='Exception' and r['source_balance'] is not None)
        assert row['difference']==D(50) and row['status']=='Exception'
        assert any(r['account']==a['2100'].name for r in run('Payables'))
        _purchase_invoice(a,s,120)
        ap=next(r for r in run('Payables') if r['source_balance'] is not None)
        assert ap['source_balance']==ap['gl_balance']==D(-120)
        assert run_daily()=={'skipped':True}
        assert run('All')
        from velora.reporting.runner import run_report
        from velora.reporting.service import export_report
        f={'scope':'Receivables','source_details':1}
        report=run_report('Financial Control Reconciliation',f)
        assert any(r.values['status']=='Source Detail' for r in report.rows)
        data,name=export_report('Financial Control Reconciliation',f)
        assert data[:2]==b'PK' and name.endswith('.xlsx')
        settings=get_doc('Finance Settings',get_list('Finance Settings',fields=['name'],limit=1)[0]['name'])
        settings.auto_control_reconciliation=1; settings.save(ignore_permissions=True)
        from velora_notify import engine
        notices=[]
        monkeypatch.setattr(engine,'trigger',lambda event,doc,key=None: notices.append((event,doc.name,key)) or 1)
        summary=run_daily()
        assert summary['notifications']>=1
        assert ('finance_control_reconciliation_exception',a['1100'].name,date.today().isoformat()) in notices
        with session_as(Session('unprivileged@example.test',frozenset())):
            with pytest.raises(PermissionDenied): run('Receivables')
    finally: velora.shutdown()


def test_investment_independent_control_balances(tmp_path):
    a,_=setup_inv(tmp_path)
    try:
        inv=fd(a,payment_mode='Upfront')
        gross=D(str(inv.expected_gross_income))
        post(make_tx(inv,'Upfront Income Received',JAN1))
        rows={r['account']:r for r in run('Investments')}
        assert rows[a['1500'].name]['source_balance']==rows[a['1500'].name]['gl_balance']==D(1000000)
        assert rows[a['2300'].name]['source_balance']==rows[a['2300'].name]['gl_balance']==-gross
        assert rows[a['1510'].name]['source_balance']==0
        assert not run('Investments',exceptions_only=True)
    finally: velora.shutdown()


def test_duplicate_exact_reference_is_never_automatically_confirmed():
    today=date.today()
    s=[dict(id='S',date=today,signed=100,reference='ABCD1234',description='Acme')]
    g=[dict(id=str(i),date=today,signed=100,refs=['ABCD1234'],text='Acme') for i in range(2)]
    results=match(s,g,auto_accept=90)
    assert len(results)==1 and results[0].confidence<90


def test_populated_inventory_and_disabled_item_are_not_omitted(tmp_path):
    from test_inventory_v012 import setup_inventory
    item,wh,inventory,grni,cogs,gain,loss=setup_inventory(tmp_path)
    try:
        doc=new_doc('Stock Entry',stock_entry_type='Material Receipt',posting_date=date.today(),warehouse=wh.name,lines=[{'item_code':item.name,'quantity':5,'basic_rate':100}]).insert(ignore_permissions=True)
        doc.submit(ignore_permissions=True)
        rows=run('Inventory',source_details=True)
        summary=next(r for r in rows if r['account']==inventory.name and r['status']!='Source Detail')
        assert summary['source_balance']==summary['gl_balance']==D(500)
        assert any(r['source_document']==item.name for r in rows if r['status']=='Source Detail')
        item.disabled=1; item.save(ignore_permissions=True)
        summary=next(r for r in run('Inventory') if r['account']==inventory.name)
        assert summary['source_balance']==D(500)
    finally: velora.shutdown()


def test_coding_rules_same_account_different_party_are_ambiguous(tmp_path):
    from types import SimpleNamespace as N
    from velora_erp.finance.doctype.bank_transaction_processor.bank_transaction_processor import _apply_coding_rules
    a,c,s=setup_cash(tmp_path)
    try:
        other=new_doc('Customer',customer_code='C002',customer_name='Other',customer_group='CG',customer_type='Company',control_account=a['1100'].name,advance_account=a['2200'].name).insert(ignore_permissions=True)
        for customer in (c,other):
            new_doc('Bank Transaction Coding Rule',priority=10,match_field='Description',match_operator='Contains',match_text='ACME',direction='Receipt',offset_account=a['1100'].name,party_type='Customer',party=customer.name).insert(ignore_permissions=True)
        line=N(amount=100,offset_account=None,description='ACME Receipt',direction='Receipt',transaction_date=date.today(),bank_reference='REF001')
        _apply_coding_rules(N(doctype='Bank Transaction Processor', transactions=[line], offset_allocations=[]))
        assert line.processing_status=='Exception' and line.offset_account is None
    finally: velora.shutdown()
