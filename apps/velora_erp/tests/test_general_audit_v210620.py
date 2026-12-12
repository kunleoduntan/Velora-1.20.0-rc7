from qa_posting_sources import post_financial_transaction, source as qa_source
from datetime import date, timedelta
from decimal import Decimal
import pytest
import velora
from velora import db, get_doc, new_doc
from velora.db.tables import get_table
from velora.exceptions import ValidationError
from sqlalchemy import update
from velora.permissions import session_as
from test_investments_v282 import setup_inv, fd
from test_treasury import _world, _draw, MAKER, APPROVER, approve_submit
from test_financial_posting_engine import _setup_company
from velora_erp.finance.posting_integrity import audit


def test_audit_nonmonetary_fields_and_header_totals(tmp_path):
    a,_=setup_inv(tmp_path)
    try:
        inv=fd(a)
        assert not audit()
        gl=get_table('Account Ledger Record')
        batch=get_table('Financial Posting Batch')
        with db.transaction() as conn:
            conn.execute(update(gl).where(gl.c.source_name==inv.name).values(line_description='Altered',dimensions={'REGION':'ALTERED'},exchange_rate=2))
            conn.execute(update(batch).where(batch.c.source_name==inv.name).values(total_base_debit=999))
        findings=' '.join(r['detail'] for r in audit())
        assert 'dimensions' in findings and 'line_description' in findings and 'exchange_rate' in findings
        assert 'Ledger totals differ from posting envelope' in findings
    finally: velora.shutdown()


def test_reject_zero_exchange_rate(tmp_path):
    bank,equity=_setup_company(tmp_path)
    try:
        with pytest.raises(ValidationError,match='greater than zero'):
            post_financial_transaction(source_doctype='Test Source',source_name='ZERO-RATE',posting_date=date.today(),currency='USD',exchange_rate=0,lines=[{'account':bank.name,'debit':100},{'account':equity.name,'credit':100}])
    finally: velora.shutdown()


def test_explicit_zero_interest_amendment(tmp_path):
    from velora_erp.treasury import service as svc
    a=_world(tmp_path,interest_rate_type='Floating',reference_rate_name='MPR',rate_spread=2,interest_rate=20)
    try:
        dd=_draw(a,days_ago=10)
        before=[Decimal(str(l.interest_due)) for l in dd.schedule]
        with session_as(MAKER):
            am=new_doc('Facility Amendment',facility=a['fac'].name,effective_date=date.today()-timedelta(days=5),reason='Interest waiver',change_interest_rate=1,new_interest_rate=0).insert()
        am=approve_submit(am)
        assert get_doc('Financing Facility',a['fac'].name).interest_rate==0
        assert svc.rate_timeline(dd)[-1][1]==0
        from velora_erp.finance.calculation_preview import visible_rate_history
        assert visible_rate_history(a['fac'].name,svc.as_date(dd.drawdown_date),Decimal(20))==svc.rate_timeline(dd)
        assert sum(l.interest_due for l in get_doc('Financing Drawdown',dd.name).schedule)<sum(before)
        with session_as(APPROVER): am.cancel(ignore_permissions=True)
        assert get_doc('Financing Facility',a['fac'].name).interest_rate==20
        assert [Decimal(str(l.interest_due)) for l in get_doc('Financing Drawdown',dd.name).schedule]==before
    finally: velora.shutdown()


def test_audit_detects_incorrect_fiscal_dates_even_when_ledger_agrees(tmp_path):
    a,_=setup_inv(tmp_path)
    try:
        inv=fd(a)
        assert not audit()
        batch=get_table('Financial Posting Batch')
        gl=get_table('Account Ledger Record')
        wrong=date(1900,1,1)
        with db.transaction() as conn:
            conn.execute(update(batch).where(batch.c.source_name==inv.name).values(posting_date=wrong))
            conn.execute(update(gl).where(gl.c.source_name==inv.name).values(posting_date=wrong))
        findings=' '.join(r['detail'] for r in audit())
        assert 'outside recorded financial year' in findings
        assert 'outside recorded financial period' in findings
    finally: velora.shutdown()


def test_posted_period_dates_cannot_be_changed(tmp_path):
    a,_=setup_inv(tmp_path)
    try:
        inv=fd(a)
        batch=get_table('Financial Posting Batch')
        with db.transaction() as conn:
            from sqlalchemy import select
            period_name,year_name=conn.execute(select(batch.c.financial_period,batch.c.financial_year).where(batch.c.source_name==inv.name)).first()
        period=get_doc('Financial Period',period_name)
        period.end_date=period.end_date-timedelta(days=1)
        with pytest.raises(ValidationError,match='with accounting postings'):
            period.save()
        year=get_doc('Financial Year',year_name)
        year.end_date=year.end_date+timedelta(days=1)
        with pytest.raises(ValidationError,match='with accounting postings'):
            year.save()
    finally: velora.shutdown()
