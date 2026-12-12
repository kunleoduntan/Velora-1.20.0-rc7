from datetime import date
import pytest
import velora
from velora import new_doc,get_doc
from velora.exceptions import ValidationError
from velora.permissions import session_as
from velora_erp.finance.engine import get_account_balance
from test_cash_transactions import setup_cash,approve,MAKER,APPROVER
from test_invoice_settlement_v271 import _sales_invoice
from test_stage1_advance_refund import receipt,refund
from test_cancel_v288 import _rows

def apply(r,i,amount):
    with session_as(MAKER):
        return new_doc('Unapplied Settlement',receipt=r.name,sales_invoice=i.name,settlement_date=date.today(),amount=amount,narration='Approved application of verified advance').insert()

def test_advance_application_and_refund_share_receipt_capacity(tmp_path):
    a,c,s=setup_cash(tmp_path)
    try:
        r=receipt(a,c,150); i=_sales_invoice(a,c,225)
        first=approve(apply(r,i,100)); i.reload()
        assert first.posting_batch and first.advance_account==a['2200'].name
        assert i.amount_settled==100
        assert get_account_balance(a['2200'].name,party_type='Customer',party=c.name)==-50
        assert get_account_balance(a['1100'].name,party_type='Customer',party=c.name)==125
        assert get_account_balance(a['1000'].name)==150
        assert get_account_balance(a['4000'].name)==-225
        rows=_rows('Account Ledger Record',source_doctype='Unapplied Settlement',source_name=first.name)
        assert len(rows)==2 and sum(x['base_debit'] for x in rows)==sum(x['base_credit'] for x in rows)==100
        receipt(a,c,200)
        pending=refund(a,c,r,20)
        with pytest.raises(ValidationError,match='exceeds available'): apply(r,i,31)
        approve(pending); approve(apply(r,i,30)); i.reload()
        assert i.amount_settled==130
        assert get_account_balance(a['2200'].name,party_type='Customer',party=c.name)==-200
        assert get_account_balance(a['1000'].name)==330
        with pytest.raises(ValidationError,match='available balance'): refund(a,c,r,1)
        with pytest.raises(ValidationError,match='exceeds available'): apply(r,i,1)
        with session_as(APPROVER):
            get_doc('Unapplied Settlement',first.name).cancel(ignore_permissions=True,reason='Reverse application')
        i.reload(); assert i.amount_settled==30
        assert get_account_balance(a['2200'].name,party_type='Customer',party=c.name)==-300
        assert get_account_balance(a['1100'].name,party_type='Customer',party=c.name)==195
        new_rows=_rows('Account Ledger Record',source_doctype='Unapplied Settlement',source_name=first.name)
        assert len(new_rows)==4 and all(x in new_rows for x in rows)
        approve(apply(r,i,100)); i.reload(); assert i.amount_settled==130
    finally: velora.shutdown()

def test_advance_cancellation_preserves_source_evidence_and_requires_reason(tmp_path):
    a,c,s=setup_cash(tmp_path)
    try:
        r=receipt(a,c,100); i=_sales_invoice(a,c,80)
        allocation=approve(apply(r,i,80)); i.reload()
        from test_cancel_v288 import _cancel
        with pytest.raises(ValidationError,match='Unapplied Settlement'):
            _cancel(r)
        with pytest.raises(ValidationError,match='Unapplied Settlement'):
            _cancel(i)
        with session_as(APPROVER):
            with pytest.raises(ValidationError,match='reason for advance cancellation'):
                get_doc('Unapplied Settlement',allocation.name).cancel(ignore_permissions=True)
            bad=get_doc('Unapplied Settlement',allocation.name);bad.amount=1
            with pytest.raises(ValidationError,match='source fields have changed'):
                bad.cancel(ignore_permissions=True,reason='Invalid mutation')
            assert get_doc('Unapplied Settlement',allocation.name).docstatus==1
            get_doc('Unapplied Settlement',allocation.name).cancel(ignore_permissions=True,reason='Correct allocation')
        assert i.reload().amount_settled==0
        before=_rows('Account Ledger Record')
        with pytest.raises(ValidationError,match='requires ERP-wide immutable cancellation'):
            _cancel(r)
        with pytest.raises(ValidationError,match='requires ERP-wide immutable cancellation'):
            _cancel(i)
        assert _rows('Account Ledger Record')==before
    finally: velora.shutdown()
