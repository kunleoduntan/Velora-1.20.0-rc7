from qa_posting_sources import post_financial_transaction, source as qa_source
from datetime import date
from decimal import Decimal
from velora.reporting.runner import run_report
from velora_erp.finance.report.account_ledger.account_ledger import format_dimensions
from test_finance_reporting import setup_finance, teardown
from test_inventory_v012 import setup_inventory, approve_and_submit
from velora import new_doc, shutdown
from velora_erp.finance.inventory.reconciliation_preview import preview


def test_account_ledger_all_and_multiple_accounts(tmp_path):
    accounts=setup_finance(tmp_path)
    try:
        post_financial_transaction(source_doctype='Test Source',source_name='MULTI',posting_date=date.today(),currency='NGN',lines=[{'account':accounts['1000'].name,'debit':30,'credit':0},{'account':accounts['4000'].name,'debit':0,'credit':30}])
        common={'from_date':date.today().isoformat(),'to_date':date.today().isoformat()}
        full=run_report('Account Ledger',common)
        assert 'All accounts' in full.title
        multi=run_report('Account Ledger',{**common,'accounts':[accounts['1000'].name,accounts['4000'].name]})
        assert '2 selected accounts' in multi.title
        assert sum(r.type=='header' for r in multi.rows)==2
        single=run_report('Account Ledger',{**common,'accounts':[accounts['1000'].name]})
        assert not any('Service Revenue' in str(r.values.get('account','')) for r in single.rows)
        assert format_dimensions({'Branch':'Lagos','Project':'P1'})=='Branch: Lagos; Project: P1'
    finally: teardown()


def test_stock_reconciliation_current_balance_preview(tmp_path):
    item, warehouse,*_=setup_inventory(tmp_path)
    try:
        # Seed with the real posting path, not an invented stock balance.
        from test_inventory_v012 import MAKER, session_as
        with session_as(MAKER):
            doc=new_doc('Stock Reconciliation',posting_date=date.today(),warehouse=warehouse.name,items=[{'item_code':item.name,'physical_qty':10,'proposed_rate':100}]).insert(ignore_permissions=True)
        approve_and_submit(doc)
        bal=preview(item.name,warehouse.name)
        assert Decimal(bal['qty'])==10
        assert Decimal(bal['rate'])==100
        assert Decimal(bal['value'])==1000
    finally: shutdown()
