from datetime import date
from decimal import Decimal
import pytest
import velora
from velora import new_doc, get_doc, get_list
from velora.permissions import session_as
from velora.exceptions import ValidationError
from velora_erp.finance.engine import post_financial_transaction
from test_cash_transactions import setup_cash, approve, MAKER
from test_invoice_settlement_v271 import _sales_invoice, _receipt
from test_posting_rounding import _invoice
from test_cancel_v288 import _cancel, _rows


def test_unknown_source_cannot_post(tmp_path):
    a,c,s=setup_cash(tmp_path)
    try:
        with pytest.raises(ValidationError, match='registered, submitted source'):
            post_financial_transaction(source_doctype='Imaginary Source',source_name='FAKE',posting_date=date.today(),currency='NGN',lines=[{'account':a['1000'].name,'debit':100},{'account':a['4000'].name,'credit':100}])
        assert not _rows('Account Ledger Record')
    finally: velora.shutdown()


def test_rounding_does_not_fall_back_to_fx_gain_loss(tmp_path):
    a,c,s=setup_cash(tmp_path)
    try:
        fs=get_doc('Finance Settings',get_list('Finance Settings',fields=['name'],limit=1)[0]['name'])
        fs.realised_exchange_gain_account=a['4000'].name; fs.realised_exchange_loss_account=a['5000'].name; fs.save(ignore_permissions=True)
        with pytest.raises(ValidationError, match='dedicated Exchange Rounding Account'):
            _invoice(a,c,1500.5,[10.01,10.01,10.01])
        assert not _rows('Account Ledger Record')
    finally: velora.shutdown()


def test_unapplied_cash_reallocation_is_not_another_gl_posting(tmp_path):
    a,c,s=setup_cash(tmp_path)
    try:
        inv=_sales_invoice(a,c,1000)
        r=approve(_receipt(a,c,[{'account':a['1100'].name,'party_type':'Customer','party':c.name,'amount':500,'entry_side':'Credit'}]))
        before=_rows('Account Ledger Record')
        with session_as(MAKER):
            alloc=new_doc('Unapplied Settlement',receipt=r.name,sales_invoice=inv.name,settlement_date=date.today(),amount=400,narration='Apply bank receipt to customer invoice per remittance advice').insert()
        alloc=approve(alloc)
        inv.reload(); assert Decimal(str(inv.amount_settled))==400
        assert _rows('Account Ledger Record')==before
        with pytest.raises(ValidationError,match='Unapplied Settlement'):
            _cancel(r)
        _cancel(alloc); inv.reload(); assert Decimal(str(inv.amount_settled))==0
        assert _rows('Account Ledger Record')==before
    finally: velora.shutdown()


def test_supplier_unapplied_cash_allocation_and_cancellation_preserves_gl(tmp_path):
    from test_invoice_settlement_v271 import _purchase_invoice
    a,c,s=setup_cash(tmp_path)
    try:
        inv=_purchase_invoice(a,s,700)
        with session_as(MAKER):
            payment=new_doc('Payment',payment_date=date.today(),posting_date=date.today(),purpose='Supplier Payment',currency='NGN',exchange_rate=1,cash_account=a['1000'].name,narration='Supplier payment on account',lines=[{'account':a['2100'].name,'amount':500,'party_type':'Supplier','party':s.name,'entry_side':'Debit'}]).insert()
        payment=approve(payment)
        before=_rows('Account Ledger Record')
        with session_as(MAKER):
            alloc=new_doc('Unapplied Settlement',payment=payment.name,purchase_invoice=inv.name,settlement_date=date.today(),amount=400,narration='Apply payment per supplier statement').insert()
        alloc=approve(alloc)
        inv.reload();assert Decimal(str(inv.amount_settled))==400
        assert _rows('Account Ledger Record')==before
        with session_as(MAKER),pytest.raises(ValidationError,match='exceeds available'):
            new_doc('Unapplied Settlement',payment=payment.name,purchase_invoice=inv.name,settlement_date=date.today(),amount=101,narration='Excess allocation').insert()
        _cancel(alloc);inv.reload();assert Decimal(str(inv.amount_settled))==0
        assert _rows('Account Ledger Record')==before
    finally:velora.shutdown()
