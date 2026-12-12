from datetime import date, timedelta
from decimal import Decimal
import pytest
import velora
from velora import get_doc, get_list, new_doc
from velora.permissions import Session, session_as
from velora.exceptions import PermissionDenied, ValidationError
from velora_erp.finance import reconciliation_history as history, reconciliation_monitor as monitor
from test_cash_transactions import setup_cash


def test_daily_snapshot_and_register_lifecycle(tmp_path,monkeypatch):
    a,_,_=setup_cash(tmp_path)
    try:
        setting=get_doc('Finance Settings',get_list('Finance Settings',fields=['name'],limit=1)[0]['name'])
        setting.auto_control_reconciliation=1; setting.save(ignore_permissions=True)
        base=dict(scope='Receivables',account=a['1100'].name,basis='Operational balances',currency='NGN',source_balance=Decimal('125'),gl_balance=Decimal('100'),difference=Decimal('25'),status='Exception',detail='Synthetic difference')
        second=dict(base,account=a['2100'].name,scope='Payables',status='Incomplete',difference=None)
        observations=[base,second]
        monkeypatch.setattr(monitor,'run',lambda: observations)
        class Day(date):
            current=date.today()
            @classmethod
            def today(cls): return cls.current
        monkeypatch.setattr(history,'date',Day)
        one=history.capture_daily(setting.name)
        assert one.exception_count==1 and one.coverage_gap_count==1 and one.observations[0]['difference']=='25'
        assert history.capture_daily(setting.name).name==one.name
        assert len(get_list(history.SNAPSHOT,fields=['name']))==1
        key=history.identity(base); key2=history.identity(second)
        case=get_doc(history.CASE,key); assert case.status=='Open'
        case.investigation_owner='Finance review team'; case.investigation_state='Investigating'; case.investigation_notes='Compare source evidence'; case.save()
        assert get_doc(history.CASE,key).investigation_owner=='Finance review team'
        with pytest.raises(ValidationError):
            changed=get_doc(history.CASE,key); changed.status='Reconciled'; changed.save()
        from velora.db.system import role_permission
        delegate = Session('reviewer@example.test', frozenset({'Control Reviewer'}))
        with session_as(delegate):
            with pytest.raises(PermissionDenied): get_doc(history.CASE,key)
        with velora.db.transaction() as conn:
            conn.execute(role_permission.insert(), [dict(role='Control Reviewer',doctype=history.CASE,permission=p,allowed=True) for p in ('read','write')])
        with session_as(delegate):
            delegated=get_doc(history.CASE,key)
            delegated.investigation_notes='Delegated review'; delegated.save()
            with pytest.raises(ValidationError):
                changed=get_doc(history.CASE,key); changed.status='Reconciled'; changed.save()
            with pytest.raises(PermissionDenied): get_doc(history.SNAPSHOT,one.name)
        case=get_doc(history.CASE,key); case.investigation_notes='Compare source evidence'; case.save()
        # A repeated scan the same day does not overwrite the evidence.
        observations[:]=[dict(base,status='Reconciled',gl_balance=Decimal('125'),difference=Decimal(0))]
        assert history.capture_daily(setting.name).observations[0]['status']=='Exception'
        Day.current+=timedelta(days=1)
        two=history.capture_daily(setting.name)
        assert two.name!=one.name and get_doc(history.CASE,key).status=='Reconciled'
        absent=get_doc(history.CASE,key2); assert absent.status=='Not Observed' and absent.latest_snapshot==one.name
        assert get_doc(history.SNAPSHOT,one.name).observations[0]['status']=='Exception'
        Day.current+=timedelta(days=1); observations[:]=[base]
        three=history.capture_daily(setting.name)
        reopened=get_doc(history.CASE,key); assert reopened.status=='Open' and reopened.resolved_on is None and reopened.latest_snapshot==three.name
        assert reopened.investigation_notes=='Compare source evidence'
        assert str(reopened.first_seen)==str(one.scan_date)
        with pytest.raises(ValidationError):
            get_doc(history.SNAPSHOT,one.name).delete(ignore_permissions=True)
        with pytest.raises(ValidationError):
            snap=get_doc(history.SNAPSHOT,one.name); snap.row_count=999; snap.save(ignore_permissions=True)
        with pytest.raises(ValidationError):
            new_doc(history.CASE,exception_id='FAKE').insert(ignore_permissions=True)
        from velora.reporting.runner import run_report
        from velora.reporting.service import export_report
        for report,filters in [('Financial Control Snapshot History',{'snapshot':one.name}),('Financial Control Exception Register',{'status':'All'}),('Financial Control Readiness',{})]:
            result=run_report(report,filters); assert result.rows
            data,filename=export_report(report,filters); assert data[:2]==b'PK' and filename.endswith('.xlsx')
        with session_as(Session('manager@example.test',frozenset({'Finance Manager','System Manager'}))):
            with pytest.raises(PermissionDenied): history.capture_daily(setting.name)
            # System Manager can READ the evidence (it has access to everything) but it is immutable: no edit, no delete, and capturing stays a service permission.
            assert get_doc(history.SNAPSHOT,one.name).name==one.name
            with pytest.raises(PermissionDenied): get_doc(history.SNAPSHOT,one.name).delete()
            with session_as(Session('nobody@example.test',frozenset({'Employee'}))):
                with pytest.raises(PermissionDenied): get_doc(history.SNAPSHOT,one.name)
                with pytest.raises(PermissionDenied): run_report('Financial Control Snapshot History',{'snapshot':one.name})
    finally: velora.shutdown()


def test_processor_surfaces_existing_voucher_before_submission(tmp_path):
    from test_cash_transactions import MAKER, approve
    a,_,_=setup_cash(tmp_path)
    try:
        with session_as(MAKER):
            voucher=new_doc('Receipt',receipt_date=date.today(),posting_date=date.today(),purpose='Other Income',currency='NGN',exchange_rate=1,cash_account=a['1000'].name,external_reference='EXACT-001',narration='Interest',lines=[dict(account=a['4000'].name,amount=100,description='Interest')]).insert()
        voucher=approve(voucher)
        with session_as(MAKER):
            processor=new_doc('Bank Transaction Processor',bank_account=a['1000'].name,currency='NGN',exchange_rate=1,import_reference='DUP-CHECK',transactions=[dict(transaction_date=date.today(),direction='Receipt',description='Interest',bank_reference='exact-001',amount=100,offset_account=a['4000'].name)]).insert()
        assert processor.exception_count==1
        assert processor.transactions[0].processing_status=='Exception'
        assert 'already matches' in processor.transactions[0].exception_reason
        with pytest.raises(ValidationError): processor.submit(ignore_permissions=True)
        assert not get_list('Receipt',filters={'source_document':processor.name},fields=['name'])
    finally: velora.shutdown()


def test_manual_reconciliation_preserves_daily_and_refreshes_cases(tmp_path, monkeypatch):
    a,_,_=setup_cash(tmp_path)
    try:
        settings=get_doc('Finance Settings',get_list('Finance Settings',fields=['name'],limit=1)[0]['name'])
        base=dict(scope='Receivables',account=a['1100'].name,basis='Operational balances',currency='NGN',source_balance=Decimal('125'),gl_balance=Decimal('100'),difference=Decimal('25'),status='Exception',detail='Test')
        observations=[base]
        monkeypatch.setattr(monitor,'run',lambda: observations)
        assert history.capture_daily(settings.name) is None
        first=history.capture_now(); assert first.scan_mode=='On Demand' and first.requested_by=='Administrator'
        settings.auto_control_reconciliation=1; settings.save(ignore_permissions=True)
        daily=history.capture_daily(settings.name); assert daily.scan_mode=='Scheduled'
        observations[:]=[dict(base,status='Reconciled',gl_balance=Decimal('125'),difference=Decimal(0))]
        latest=history.capture_now()
        assert len({first.name,daily.name,latest.name})==3
        assert history.summary()['latest']['name']==latest.name
        assert history.summary()['cases']['Reconciled']==1
        assert history.capture_daily(settings.name).name==daily.name
        assert get_doc(history.SNAPSHOT,daily.name).observations[0]['status']=='Exception'
        from velora.reporting.service import export_report
        data,name=export_report('Financial Control Snapshot History',{'snapshot':latest.name})
        assert data[:2]==b'PK' and name.endswith('.xlsx')
        from velora.reporting.runner import run_report
        assert len(run_report('Financial Control Snapshot History',{'snapshot':first.name,'scope':'Receivables','status':'Exception'}).rows)==1
        assert not run_report('Financial Control Snapshot History',{'snapshot':latest.name,'status':'Needs attention'}).rows
        ready=run_report('Financial Control Readiness',{})
        assert any(r.values['detail']==latest.name for r in ready.rows)
        observations.clear()
        with pytest.raises(ValidationError): history.capture_now()
        assert history.summary()['latest']['name']==latest.name
        with session_as(Session('unprivileged@example.test',frozenset())):
            with pytest.raises(PermissionDenied): history.capture_now()
            with pytest.raises(PermissionDenied): history.summary()
    finally: velora.shutdown()
