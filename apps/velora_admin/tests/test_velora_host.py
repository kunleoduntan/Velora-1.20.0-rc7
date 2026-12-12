"""Velora Admin on a real Velora site beside VeloraERP: loads, installs, renames old tables."""
import json
import os

import pytest
from sqlalchemy import text

import velora
from velora import db, new_doc


@pytest.fixture()
def site(tmp_path):
    pg = os.environ.get("VELORA_ADMIN_TEST_PG_URL")
    velora.configure(db_url=pg or f"sqlite:///{tmp_path / 'adm.db'}", apps=["velora_erp", "velora_projectone", "velora_admin"], developer_mode=True)
    velora.init()
    if pg:
        from sqlalchemy import MetaData
        with db.transaction() as conn:
            md = MetaData()
            md.reflect(conn)
            md.drop_all(conn)
    velora.migrate()
    yield
    velora.shutdown()


def test_doctypes_load_without_the_administrative_prefix(site):
    names = _doctypes()
    for new in ("Request", "Request Type", "Service", "Task", "Vendor", "Facility", "Trip", "Knowledge Article"):
        assert new in names
    for old in ("Administrative Request", "Administrative Task", "Administrative Vendor", "Administrative Service"):
        assert old not in names
    for kept in ("Administrative Vehicle", "Administrative Visitor", "Administrative Travel Request", "Administrative Event", "Administrative Correspondence"):
        assert kept in names                                  # the bare name already exists in this app, so the prefix stays


def test_the_upgrade_patch_renames_old_tables(site):
    from velora.db.tables import table_name
    from velora_admin.patches.v1_9 import drop_administrative_prefix as p
    old, new = table_name("Administrative Task"), table_name("Task")
    with db.transaction() as c:
        c.execute(text(f'ALTER TABLE "{new}" RENAME TO "{old}"'))
        c.execute(text(f"INSERT INTO \"{old}\" (name) VALUES ('T-1')"))
    p.execute()
    with db.transaction() as c:
        assert c.execute(text(f'SELECT name FROM "{new}"')).scalars().all() == ["T-1"]
    p.execute()                                                   # running again changes nothing


def _doctypes():
    from velora.meta.registry import registry
    return {m.name for m in registry.all()}


def test_registered_module_dashboard_reports(site):
    """Real migrated application tables with synthetic report-only rows."""
    from velora.db.tables import get_table
    from velora.reporting.runner import run_report
    from velora.permissions import Session, session_as
    from velora.exceptions import PermissionDenied
    from velora.meta.registry import registry
    specs = {
        'Admin Request Status': 'Request', 'Admin Renewal Status': 'Renewal Register',
        'Admin Facility Work Orders': 'Facility Work Order', 'Admin Contract Status': 'Contract',
        'Project Portfolio Status': 'Project', 'Project Milestone Status': 'Project Milestone',
        'Project Task Status': 'Project Task', 'Project Risk Status': 'Project Risk',
    }
    with db.transaction() as c:
        request = get_table('Request')
        c.execute(request.insert(), [dict(name='QA-R1', status='Draft', docstatus=0), dict(name='QA-R2', status='Completed',docstatus=1),dict(name='QA-R3',status='Cancelled',docstatus=2)])
        project = get_table('Project')
        c.execute(project.insert(), [dict(name='QA-P1', project_code='QA-P1', status='Active'),dict(name='QA-P2',project_code='QA-P2',status='Active')])
    for name, dt in specs.items():
        assert registry.report(name).ref_doctype==dt
        result=run_report(name,{}).to_dict()
        assert result['report_name']==name
        if name in ('Admin Request Status','Project Portfolio Status'):
            assert [r['values']['m_0'] for r in result['rows'] if r['type']=='total']==[2.0]
    with session_as(Session('nobody')):
        for name in specs:
            with pytest.raises(PermissionDenied):run_report(name,{})
    from velora.reporting.service import export_report
    from openpyxl import load_workbook
    from io import BytesIO
    for name in ('Admin Request Status','Project Portfolio Status'):
        data,filename=export_report(name,{})
        assert filename.endswith('.xlsx') and load_workbook(BytesIO(data)).active.max_row>1
