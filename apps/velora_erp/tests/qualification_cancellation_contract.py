"""Mandatory acceptance for the established Velora cancellation contract.

Original active postings are removed; source document and protected cancellation
log remain. Advance utilisation's previously implemented scoped reversal tests
remain separate. This is not an append-only ledger certification.
"""
import json
from datetime import date
from decimal import Decimal

import velora
from velora import get_doc, new_doc
from velora.permissions import session_as
from test_cash_transactions import setup_cash, approve, MAKER, APPROVER
from test_invoice_settlement_v271 import _sales_invoice, _receipt, _line
from test_cancel_v288 import _rows
from test_inventory_v012 import setup_inventory, approve_and_submit
from velora_erp.finance.engine import get_account_balance
from velora_erp.finance.inventory.ledger import get_stock_balance


def D(value):
    return Decimal(str(value or 0))


def indexed(rows):
    return {r['name']:r for r in rows}


def snapshot(rows):
    return json.loads(json.dumps(rows,default=str))


def assert_removed(before, removed, after):
    assert removed, 'Test must generate original evidence'
    names={r['name'] for r in removed}
    assert indexed(after)==indexed([r for r in before if r['name'] not in names])


def cancellation_log(doc,reason):
    logs=_rows('Posting Cancellation Log',source_doctype=doc.doctype,source_name=doc.name)
    assert len(logs)==1 and logs[0]['reason']==reason and logs[0]['cancelled_by']
    return logs[0]


def test_ordinary_receipt_cancellation_removes_active_postings_and_preserves_audit(tmp_path):
    accounts,customer,_=setup_cash(tmp_path)
    try:
        inv=_sales_invoice(accounts,customer,1000)
        receipt=approve(_receipt(accounts,customer,[_line(accounts,customer,inv,400)]))
        before=_rows('Account Ledger Record');batches=_rows('Financial Posting Batch')
        removed=[r for r in before if r['source_doctype']=='Receipt' and r['source_name']==receipt.name]
        removed_batches=[r for r in batches if r['source_doctype']=='Receipt' and r['source_name']==receipt.name]
        with session_as(APPROVER):
            get_doc('Receipt',receipt.name).cancel(reason='Qualification correction')
        assert get_doc('Receipt',receipt.name).docstatus==2
        assert get_account_balance(accounts['1000'].name)==D(0)
        assert D(get_doc('Sales Invoice',inv.name).amount_settled)==0
        assert_removed(before,removed,_rows('Account Ledger Record'))
        assert_removed(batches,removed_batches,_rows('Financial Posting Batch'))
        log=cancellation_log(receipt,'Qualification correction')
        assert log['ledger_rows_removed']==len(removed)
        assert indexed(log['snapshot']['account_ledger'])==indexed(snapshot(removed))
    finally:
        velora.shutdown()


def test_stock_cancellation_removes_active_postings_and_preserves_audit(tmp_path):
    item,warehouse,*_=setup_inventory(tmp_path)
    try:
        with session_as(MAKER):
            stock=new_doc('Stock Reconciliation',posting_date=date.today(),warehouse=warehouse.name,
                          remarks='Qualification opening count',items=[{'item_code':item.name,'physical_qty':10,'proposed_rate':100}]).insert(ignore_permissions=True)
        stock=approve_and_submit(stock)
        before=_rows('Stock Ledger Record');gl=_rows('Account Ledger Record');batches=_rows('Financial Posting Batch')
        removed=[r for r in before if r['voucher_type']==stock.doctype and r['voucher_no']==stock.name]
        removed_gl=[r for r in gl if r['source_doctype']==stock.doctype and r['source_name']==stock.name]
        removed_batches=[r for r in batches if r['source_doctype']==stock.doctype and r['source_name']==stock.name]
        assert D(get_stock_balance(item.name,warehouse.name)['qty'])==10
        with session_as(APPROVER):
            get_doc('Stock Reconciliation',stock.name).cancel(reason='Qualification correction')
        assert get_doc('Stock Reconciliation',stock.name).docstatus==2
        balance=get_stock_balance(item.name,warehouse.name)
        assert D(balance['qty'])==D(balance['value'])==0
        assert_removed(before,removed,_rows('Stock Ledger Record'))
        assert_removed(gl,removed_gl,_rows('Account Ledger Record'))
        assert_removed(batches,removed_batches,_rows('Financial Posting Batch'))
        log=cancellation_log(stock,'Qualification correction')
        assert log['stock_rows_removed']==len(removed) and log['ledger_rows_removed']==len(removed_gl)
        assert indexed(log['snapshot']['stock_ledger'])==indexed([{k:str(v) if v is not None else None for k,v in r.items()} for r in removed])
        assert indexed(log['snapshot']['account_ledger'])==indexed(snapshot(removed_gl))
    finally:
        velora.shutdown()
