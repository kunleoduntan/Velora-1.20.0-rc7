"""Concurrent capture regression on SQLite or a disposable PostgreSQL database."""
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from decimal import Decimal
from test_cash_transactions import setup_cash
from velora import get_doc, get_list, shutdown
from velora.db import get_engine
from velora.permissions import ADMINISTRATOR, session_as
from velora_erp.finance import reconciliation_history as h, reconciliation_monitor as m


def test_concurrent_daily_and_manual_snapshots(tmp_path, monkeypatch):
    accounts, _, _ = setup_cash(tmp_path)
    try:
        setting = get_doc('Finance Settings', get_list('Finance Settings', fields=['name'], limit=1)[0]['name'])
        setting.auto_control_reconciliation = 1
        setting.save(ignore_permissions=True)
        row = dict(scope='Receivables', account=accounts['1100'].name, basis='Operational balances', currency='NGN', source_balance=Decimal('125'), gl_balance=Decimal('100'), difference=Decimal('25'), status='Exception', detail='Concurrent synthetic observation')
        monkeypatch.setattr(m, 'run', lambda: [row.copy()])
        print('Database dialect:', get_engine().dialect.name)
        if os.environ.get('VELORA_ERP_TEST_PG_URL'):
            assert get_engine().dialect.name == 'postgresql', 'PostgreSQL gate must not pass using SQLite'
        barrier = Barrier(3)
        def worker(manual):
            with session_as(ADMINISTRATOR):
                barrier.wait(timeout=10)
                return (h.capture_now() if manual else h.capture_daily(setting.name)).name
        with ThreadPoolExecutor(max_workers=3) as pool:
            jobs = [pool.submit(worker, flag) for flag in (False, False, True)]
            daily1, daily2, manual = [f.result(timeout=30) for f in jobs]
        assert daily1 == daily2 and manual != daily1
        assert len(get_list(h.SNAPSHOT, fields=['name'])) == 2
        assert len(get_list(h.CASE, fields=['name'])) == 1
        assert get_doc(h.CASE, h.identity(row)).status == 'Open'
    finally:
        shutdown()
