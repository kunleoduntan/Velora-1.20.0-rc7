from datetime import date
from decimal import Decimal as D
import pytest
import velora
from velora import new_doc,get_doc
from velora.exceptions import ValidationError
from velora.permissions import session_as
from velora_erp.finance.engine import get_account_balance
from test_cash_transactions import setup_cash,approve,MAKER,APPROVER
from test_cancel_v288 import _rows
T=date.today()
def receipt(a,c,amount,purpose='Customer Advance'):
    with session_as(MAKER):
        d=new_doc('Receipt',receipt_date=T,posting_date=T,purpose=purpose,currency='NGN',exchange_rate=1,cash_account=a['1000'].name,narration='Verified customer payment',lines=[{'account':a['2200' if purpose=='Customer Advance' else '1100'].name,'amount':amount,'party_type':'Customer','party':c.name,'entry_side':'Credit'}]).insert()
    return approve(d)
def refund(a,c,r,amount,account=None):
    with session_as(MAKER):
        return new_doc('Payment',payment_date=T,posting_date=T,purpose='Customer Refund',refund_receipt=r.name if r else None,currency='NGN',exchange_rate=1,cash_account=a['1000'].name,narration='Return of unused funds',party_type='Customer',customer=c.name,amount=amount,account=account).insert()
def test_partial_refund_and_source_cap(tmp_path):
    a,c,s=setup_cash(tmp_path)
    try:
        r=receipt(a,c,150); first=approve(refund(a,c,r,60))
        assert first.lines[0].account==a['2200'].name
        assert get_account_balance(a['2200'].name,party_type='Customer',party=c.name)==D('-90')
        assert get_account_balance(a['1000'].name)==90
        assert get_account_balance(a['1100'].name)==get_account_balance(a['4000'].name)==0
        rows=_rows('Account Ledger Record',source_doctype='Payment',source_name=first.name)
        assert len(rows)==2 and sum(D(str(x['base_debit'])) for x in rows)==sum(D(str(x['base_credit'])) for x in rows)==60
        receipt(a,c,200)
        with pytest.raises(ValidationError,match='available balance'): refund(a,c,r,91)
        with pytest.raises(ValidationError,match='Customer Advance Account'): refund(a,c,r,5,a['1100'].name)
        with pytest.raises(ValidationError,match='Receivables Control Account'): refund(a,c,None,5,a['2200'].name)
        pending=refund(a,c,r,50)
        with pytest.raises(ValidationError,match='available balance'): refund(a,c,r,41)
        approve(pending); approve(refund(a,c,r,40))
        assert get_account_balance(a['2200'].name,party_type='Customer',party=c.name)==-200
        assert get_account_balance(a['1000'].name)==200
        with pytest.raises(ValidationError,match='available balance'): refund(a,c,r,1)
        with session_as(APPROVER):
            original=get_doc('Receipt',r.name); original.flags.ignore_links=True
            with pytest.raises(ValidationError,match='linked submitted customer refund'): original.cancel(ignore_permissions=True,reason='Test dependency guard')
        assert get_doc('Receipt',r.name).docstatus==1
        with session_as(APPROVER):
            saved=get_doc('Payment',first.name)
            saved.cancel(ignore_permissions=True,reason='Reverse posted refund')
        assert get_doc('Payment',first.name).docstatus==2
        result=_rows('Account Ledger Record',source_doctype='Payment',source_name=first.name)
        assert len(result)==4 and all(x in result for x in rows)
        assert get_account_balance(a['2200'].name,party_type='Customer',party=c.name)==-260
        assert get_account_balance(a['1000'].name)==260
        approve(refund(a,c,r,60))
    finally: velora.shutdown()
def test_ordinary_refund(tmp_path):
    a,c,s=setup_cash(tmp_path)
    try:
        r=receipt(a,c,100,'Customer Receipt'); d=approve(refund(a,c,r,30))
        assert d.lines[0].account==a['1100'].name
        assert get_account_balance(a['1100'].name,party_type='Customer',party=c.name)==-70
        assert get_account_balance(a['2200'].name)==0
        assert get_account_balance(a['1000'].name)==70
    finally: velora.shutdown()
