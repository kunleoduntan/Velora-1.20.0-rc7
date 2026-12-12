from datetime import date
from decimal import Decimal
import velora
from velora import new_doc
from velora.permissions import session_as
from test_cash_transactions import setup_cash, approve, MAKER
from test_ifrs_allowances import _acct
from velora_erp.finance.report.statutory_remittance_posting_audit.statutory_remittance_posting_audit import compare, execute


def test_tax_payment_posting_audit_is_read_only(tmp_path):
    a,_,_=setup_cash(tmp_path)
    try:
        tax=_acct('2905','Statutory payable','TAX_PAYABLE','Liability')
        def payment(ref, settlement):
            with session_as(MAKER):
                p=new_doc('Payment',payment_date=date.today(),posting_date=date.today(),purpose='Tax Payment',currency='NGN',exchange_rate=1,cash_account=a['1000'].name,narration='Statutory remittance QA evidence',external_reference=ref,lines=[{'account':tax.name,'amount':100,'entry_side':'Debit','settlement_reference':settlement}]).insert()
            return approve(p)
        x=payment('BANK-1','AUTHORITY-1'); y=payment('BANK-2',None)
        from test_cancel_v288 import _rows
        before=_rows('Account Ledger Record')
        rows={r['payment']:r for r in compare(tax.name,date.today(),date.today())}
        assert rows[x.name]['status']=='Review' and rows[x.name]['source_debit']==Decimal(100) and rows[x.name]['difference']==0
        assert rows[y.name]['status']=='Evidence missing'
        execute({'account':tax.name,'from_date':date.today(),'to_date':date.today()})
        from velora.reporting.service import export_report
        from openpyxl import load_workbook
        from io import BytesIO
        data=export_report('Statutory Remittance Posting Audit',{'account':tax.name,'from_date':str(date.today()),'to_date':str(date.today())})[0]
        book=load_workbook(BytesIO(data),read_only=True)
        assert any('BANK-1'==v for sheet in book.worksheets for row in sheet.values for v in row)
        book.close()
        assert _rows('Account Ledger Record')==before
    finally: velora.shutdown()
