#!/usr/bin/env python3
"""Run real PostgreSQL integration on a disposable, initially empty test database.
WARNING: ERP test fixtures DROP ALL tables in this database between tests.
"""
import os, subprocess, sys
from pathlib import Path
from qualification_prerequisites import check_postgres
root=Path(__file__).resolve().parents[1]
try:
    check_postgres()
except ValueError as exc:
    raise SystemExit(str(exc)) from None
env=os.environ.copy(); env.pop('VELORA_TEST_PG_URL',None); env['PYTHONPATH']=os.pathsep.join(str(root/x) for x in ('.','apps/velora_erp','apps/velora_erp/tests','apps/velora_projectone','tests/fixtures/legacy_apps/velora_accounts','tests/fixtures/legacy_apps/velora_demo','apps/velora_admin','apps/velora_governance'))
files=['qualification_cancellation_contract.py','test_stage1_advance_application.py','test_stage1_advance_refund.py','test_financial_control_concurrency_v11922.py','test_reconciliation_history_v210617.py','test_canonical_batch_documents.py','test_bank_reconciliation_v279.py','test_period_close_v031.py','test_ifrs_allowances.py','test_explainable_gl_v210623.py','test_investment_posting_v210623.py','test_tax_management.py','test_statutory_remittance_posting_audit.py']
raise SystemExit(subprocess.call([sys.executable,'-m','pytest','-q','-s',*[str(root/'apps/velora_erp/tests'/f) for f in files]],cwd=root,env=env))
