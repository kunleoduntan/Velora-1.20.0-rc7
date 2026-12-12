"""Disposable combined-company migration and native EnergyOne report/Excel qualification."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json, io
import velora
from velora.meta.registry import registry
from velora.reporting.runner import run_report, can_run
from velora.reporting.service import export_report
from openpyxl import load_workbook
from velora.app_hubs import visible_app_hubs
from velora.permissions import has_permission

with TemporaryDirectory() as td:
    velora.init(velora.configure(db_url='sqlite:///'+str(Path(td)/'test.db'),apps=['velora_erp','velora_projectone','velora_admin','velora_governance','velora_notify','velora_search','energyone'],developer_mode=True))
    try:
        velora.migrate()
        hubs=[h for h in visible_app_hubs(registry,lambda d:has_permission(d,'read'),can_run) if h['app']=='energyone']
        assert len(hubs)==17
        print('Combined metadata and migration:',len(registry.all()),'DocTypes;',len(hubs),'EnergyOne hubs',flush=True)
        names=sorted({json.loads(p.read_text())['name'] for p in (Path(__file__).resolve().parents[1]/'energyone'/'report').glob('*/*.json')})
        failures=[]; passed=0
        for name in names:
            try:
                result=run_report(name,{})
                data,filename=export_report(name,{})
                assert filename.endswith('.xlsx')
                wb=load_workbook(io.BytesIO(data),read_only=True);assert wb.sheetnames;wb.close()
                passed+=1
            except Exception as exc:
                failures.append({'report':name,'error':f'{type(exc).__name__}: {exc}'})
        print(json.dumps({'reports':len(names),'executed_and_excel_validated':passed,'failures':failures},indent=2),flush=True)
        assert not failures
    finally:velora.shutdown()
